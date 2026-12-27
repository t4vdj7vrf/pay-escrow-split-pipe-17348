# SPDX-License-Identifier: MIT
"""Pure-stdlib HTTP test helpers and real background uvicorn server fixture (zero httpx)."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import uvicorn


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(
    port: int,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict[str, Any]]:
    """Send a synchronous HTTP JSON request using Python stdlib http.client."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Accept": "application/json"}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        data = json.loads(raw) if raw else {}
        return resp.status, data
    finally:
        conn.close()


@contextmanager
def live_api_server(asgi_app: Any) -> Iterator[int]:
    """Run a real uvicorn ASGI server on an ephemeral loopback port in a daemon thread."""
    port = _find_free_port()
    config = uvicorn.Config(asgi_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 10.0
    ready = False
    while time.monotonic() < deadline:
        try:
            status, _ = http_json(port, "GET", "/health", timeout=1.0)
            if status == 200:
                ready = True
                break
        except OSError:
            time.sleep(0.05)
    if not ready:
        server.should_exit = True
        thread.join(timeout=3.0)
        raise RuntimeError(f"Uvicorn server failed to become healthy on port {port}")

    try:
        yield port
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
