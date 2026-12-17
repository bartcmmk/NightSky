from __future__ import annotations

import threading

from nightsky_tool.server import run_server


_server_started = False
_server_lock = threading.Lock()


def start_server() -> None:
    global _server_started
    with _server_lock:
        if _server_started:
            return
        _server_started = True

    try:
        run_server(host="127.0.0.1", port=8765)
    except Exception:
        with _server_lock:
            _server_started = False
        raise
