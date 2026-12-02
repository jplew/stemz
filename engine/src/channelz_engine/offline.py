"""Enforce the local-first promise in-process.

`enforce()` makes any attempt to open a network connection from this process raise
`NetworkBlockedError`, and sets the HuggingFace/torch offline flags so libraries fail fast
instead of reaching for the network. Only the explicit `models fetch` command is allowed to
use the network, and it never calls `enforce()`.
"""
from __future__ import annotations

import os
import socket

_ENFORCED = False
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_create_connection = socket.create_connection
_orig_getaddrinfo = socket.getaddrinfo


class NetworkBlockedError(OSError):
    pass


def _is_local_family(sock: socket.socket) -> bool:
    return getattr(socket, "AF_UNIX", None) is not None and sock.family == socket.AF_UNIX


def _blocked(*_args, **_kwargs):
    raise NetworkBlockedError("Channelz is running offline: network access is disabled for processing")


def _guarded_connect(self, address):
    if _is_local_family(self):
        return _orig_connect(self, address)
    _blocked()


def _guarded_connect_ex(self, address):
    if _is_local_family(self):
        return _orig_connect_ex(self, address)
    _blocked()


def enforce() -> None:
    global _ENFORCED
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]
    _ENFORCED = True


def release() -> None:
    """Undo `enforce()` (used by tests)."""
    global _ENFORCED
    socket.socket.connect = _orig_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _orig_connect_ex  # type: ignore[method-assign]
    socket.create_connection = _orig_create_connection
    socket.getaddrinfo = _orig_getaddrinfo
    for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        os.environ.pop(key, None)
    _ENFORCED = False


def is_enforced() -> bool:
    return _ENFORCED
