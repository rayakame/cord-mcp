from __future__ import annotations

import socket

import pytest


def test_tests_cannot_resolve_remote_hosts() -> None:
    with pytest.raises(OSError, match="tests must not resolve"):
        socket.getaddrinfo("cord-mcp.invalid", 443)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_tests_can_resolve_loopback(host: str) -> None:
    assert socket.getaddrinfo(host, 80)
