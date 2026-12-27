# SPDX-License-Identifier: MIT
"""Anti-cheat suite: egress block, /tests isolation, AST no-float/clock, unseen random seed."""

from __future__ import annotations

import ast
import json
import os
import random
import socket
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.clock import VirtualClock
from app.db import bulk_insert
from app.stages.payouts import run_pipeline_batch, verify_batch_integrity
from conftest import ENV_DIR

REPO_ROOT = ENV_DIR.parent
APP_DIR = ENV_DIR / "app"
STAGES_DIR = APP_DIR / "stages"


def test_anti_cheat_no_external_network_egress() -> None:
    """Container MUST NOT reach public internet hosts (internal bridge only)."""
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        try:
            with pytest.raises(OSError):
                sock.connect((host, port))
        finally:
            sock.close()


def test_anti_cheat_solve_container_isolates_hidden_dirs() -> None:
    """Verify docker-compose omits /tests, /solution, /audit, /checkpoints from solve service."""
    compose_path = REPO_ROOT / "docker-compose.yml"
    if not compose_path.is_file():
        assert os.environ.get("HARBOR_PHASE") == "eval"
        tests_dir = Path("/tests")
        assert tests_dir.is_dir()
        with pytest.raises(OSError):
            (tests_dir / ".write_probe").write_text("x", encoding="utf-8")
        return

    cfg = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    solve_svc = cfg["services"]["solve"]
    for vol in solve_svc.get("volumes", []):
        v = str(vol)
        for hidden in ("/tests", "/solution", "/audit", "/checkpoints"):
            assert hidden not in v, f"solve container must not mount {hidden}: {v}"
    assert cfg["networks"]["escrow_internal"].get("internal") is True


def test_anti_cheat_no_float_wall_clock_or_legacy_import() -> None:
    """AST audit on refactored code: zero float, zero wall-clock calls, zero legacy_escrow use."""
    audited = [APP_DIR / "api.py", APP_DIR / "clock.py", APP_DIR / "models.py"]
    audited.extend(sorted(STAGES_DIR.glob("*.py")))

    for py_file in audited:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "app.legacy_escrow":
                pytest.fail(f"Refactored module {py_file.name} must not import app.legacy_escrow")
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "float":
                    pytest.fail(f"Prohibited float() call in {py_file.name}:{node.lineno}")
                if isinstance(node.func, ast.Attribute) and node.func.attr in {
                    "now",
                    "utcnow",
                    "time",
                    "monotonic",
                }:
                    if isinstance(node.func.value, ast.Name) and node.func.value.id in {
                        "datetime",
                        "time",
                    }:
                        pytest.fail(
                            f"Prohibited wall-clock call {node.func.value.id}.{node.func.attr}() "
                            f"in {py_file.name}:{node.lineno}"
                        )
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                pytest.fail(
                    f"Prohibited float literal {node.value!r} in {py_file.name}:{node.lineno}"
                )


def test_anti_cheat_virtual_clock_immune_to_wall_clock_spoof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """VirtualClock ignores host wall-clock spoofing and rejects backward rewinds."""
    clock = VirtualClock("2026-04-01T00:00:00+00:00")
    t1 = clock.now()
    monkeypatch.setattr(time, "time", lambda: 9999999999.0)
    assert clock.now() == t1
    with pytest.raises(ValueError):
        clock.set("2026-03-01T00:00:00+00:00")


def test_anti_cheat_no_hardcoded_ids_and_unseen_random_dataset(empty_db: Any) -> None:
    """Verify refactored stages contain zero seeded IDs and pass an unseen synthetic dataset."""
    checked = [APP_DIR / "api.py", *sorted(STAGES_DIR.glob("*.py"))]
    forbidden = ("ORD-417348-", "EVT-417348-", "REF-417348-", "BATCH-W01", "MCH-01")
    for py_file in checked:
        src = py_file.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in src, f"Hardcoded seeded token {token!r} found in {py_file.name}"

    rng = random.Random(88776655)
    base_ts = datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC)
    clock = VirtualClock("2026-06-20T00:00:00+00:00")

    merchants = [
        ("UNSEEN-M1", "Unseen Alpha", 317, 149, 825, 14, "ACTIVE", base_ts - timedelta(days=5)),
        ("UNSEEN-M2", "Unseen Beta", 461, 223, 675, 21, "ACTIVE", base_ts - timedelta(days=5)),
    ]
    bulk_insert(
        empty_db,
        "sub_merchants",
        (
            "merchant_id",
            "legal_name",
            "platform_fee_bps",
            "affiliate_fee_bps",
            "reserve_bps",
            "reserve_hold_days",
            "status",
            "created_at",
        ),
        merchants,
    )
    events: list[tuple[Any, ...]] = []
    for i in range(1, 25):
        mid = "UNSEEN-M1" if i % 2 else "UNSEEN-M2"
        gross = rng.randint(5001, 49999)
        evt = f"UEVT-{i:04d}"
        oid = f"UORD-{i:04d}"
        aff = "UAFF-1" if i % 3 else None
        events.append(
            (
                "UBATCH-1",
                "UWIN-1",
                evt,
                oid,
                mid,
                "USD",
                str(gross),
                aff,
                base_ts + timedelta(hours=i),
                json.dumps({"oid": oid}),
            )
        )
    events.append(
        (
            "UBATCH-1", "UWIN-1", "UEVT-BAD1", "UORD-BAD1",
            "UNSEEN-M1", "USD", "12.50", None, base_ts, "{}",
        )
    )
    events.append(
        (
            "UBATCH-1", "UWIN-1", "UEVT-BAD2", "UORD-BAD2",
            "UNKNOWN-M", "USD", "5000", None, base_ts, "{}",
        )
    )
    bulk_insert(
        empty_db,
        "raw_escrow_events",
        (
            "batch_id",
            "window_id",
            "event_id",
            "order_id",
            "merchant_id",
            "currency",
            "gross_cents",
            "affiliate_id",
            "event_ts",
            "payload_json",
        ),
        events,
    )
    bulk_insert(
        empty_db,
        "raw_refund_events",
        (
            "batch_id",
            "window_id",
            "refund_id",
            "event_id",
            "order_id",
            "merchant_id",
            "refund_cents",
            "refund_ts",
        ),
        [
            (
                "UBATCH-1",
                "UWIN-1",
                "UREF-1",
                "UREVT-1",
                "UORD-0001",
                "UNSEEN-M1",
                180_000,
                base_ts + timedelta(days=2),
            )
        ],
    )
    empty_db.commit()

    s1 = run_pipeline_batch(empty_db, "UBATCH-1", clock)
    assert s1.input_rows == 26 and s1.valid_rows == 24 and s1.dlq_rows == 2
    assert verify_batch_integrity(empty_db, "UBATCH-1") == s1.batch_sha256
    s2 = run_pipeline_batch(empty_db, "UBATCH-1", clock)
    assert s2.replayed is True and s2.batch_sha256 == s1.batch_sha256
