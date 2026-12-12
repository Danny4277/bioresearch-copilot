"""The tests' no-network guard: any connection to a real host fails the test.

Loopback is allowed. On Windows, asyncio (used by Streamlit's test harness) builds its
internal socket pair by connecting to 127.0.0.1, which is not the network.
"""

from __future__ import annotations

import socket

MESSAGE = "a test tried to open a real network connection"


def is_loopback(address) -> bool:
    host = address[0] if isinstance(address, (tuple, list)) and address else address
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    return isinstance(host, str) and (host in ("::1", "localhost") or host.startswith("127."))


def install(monkeypatch) -> None:
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    create_connection, getaddrinfo = socket.create_connection, socket.getaddrinfo

    def guarded_connect(self, address):
        if is_loopback(address):
            return connect(self, address)
        raise AssertionError(f"{MESSAGE}: {address!r}")

    def guarded_connect_ex(self, address):
        if is_loopback(address):
            return connect_ex(self, address)
        raise AssertionError(f"{MESSAGE}: {address!r}")

    def guarded_create_connection(address, *args, **kwargs):
        if is_loopback(address):
            return create_connection(address, *args, **kwargs)
        raise AssertionError(f"{MESSAGE}: {address!r}")

    def guarded_getaddrinfo(host, *args, **kwargs):
        if is_loopback((host,)):
            return getaddrinfo(host, *args, **kwargs)
        raise AssertionError(f"{MESSAGE}: {host!r}")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
