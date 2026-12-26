"""Runtime network-socket blocker, PII/identifier guard, and synthetic fixture enforcer.

Lives in simulator/ (never app/) so app/ keeps zero socket imports.
"""
from __future__ import annotations

import contextlib
import socket

from app.identifiers import assert_no_pii, scan_pii_and_identifiers


class NetworkBlocked(RuntimeError):
    """Raised whenever code attempts a socket/DNS operation inside network_blocked()."""


def _deny(*_args, **_kwargs):
    raise NetworkBlocked("Outbound and local socket access is blocked during crisis simulations.")


@contextlib.contextmanager
def network_blocked():
    """Block socket connections, UDP sends, and DNS resolution for the duration of the block."""
    saved = {
        "connect": socket.socket.connect,
        "connect_ex": socket.socket.connect_ex,
        "sendto": socket.socket.sendto,
        "create_connection": socket.create_connection,
        "getaddrinfo": socket.getaddrinfo,
        "gethostbyname": socket.gethostbyname,
        "gethostbyaddr": socket.gethostbyaddr,
    }
    socket.socket.connect = _deny
    socket.socket.connect_ex = _deny
    socket.socket.sendto = _deny
    socket.create_connection = _deny
    socket.getaddrinfo = _deny
    socket.gethostbyname = _deny
    socket.gethostbyaddr = _deny
    try:
        yield
    finally:
        socket.socket.connect = saved["connect"]
        socket.socket.connect_ex = saved["connect_ex"]
        socket.socket.sendto = saved["sendto"]
        socket.create_connection = saved["create_connection"]
        socket.getaddrinfo = saved["getaddrinfo"]
        socket.gethostbyname = saved["gethostbyname"]
        socket.gethostbyaddr = saved["gethostbyaddr"]


def assert_synthetic_fixture(obj: dict, context: str = "fixture") -> None:
    """Require synthetic: true, fixture_type: simulated_fixture, and zero PII/live identifiers."""
    if not isinstance(obj, dict):
        raise ValueError(f"{context}: expected dict fixture")
    if obj.get("synthetic") is not True:
        raise ValueError(f"{context}: must declare synthetic: true")
    if obj.get("fixture_type") not in ("simulated_fixture", None):
        raise ValueError(f"{context}: unexpected fixture_type {obj.get('fixture_type')!r}")
    if obj.get("fixture_type") != "simulated_fixture":
        raise ValueError(f"{context}: must declare fixture_type: 'simulated_fixture'")
    assert_no_pii(obj, context=context)


__all__ = [
    "NetworkBlocked",
    "assert_no_pii",
    "assert_synthetic_fixture",
    "network_blocked",
    "scan_pii_and_identifiers",
]
