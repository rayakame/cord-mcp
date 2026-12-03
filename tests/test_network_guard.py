from __future__ import annotations

import socket
import types
from typing import Any

import aiohttp.resolver
import pytest


def test_tests_cannot_resolve_remote_hosts() -> None:
    with pytest.raises(OSError, match="tests must not resolve"):
        socket.getaddrinfo("cord-mcp.invalid", 443)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_tests_can_resolve_loopback(host: str) -> None:
    assert socket.getaddrinfo(host, 80)


async def test_tests_cannot_resolve_remote_hosts_through_the_aiohttp_default_resolver() -> None:
    resolver = aiohttp.resolver.DefaultResolver()
    try:
        with pytest.raises(OSError, match="tests must not resolve"):
            await resolver.resolve("cord-mcp.invalid", 443)
    finally:
        await resolver.close()


async def test_tests_cannot_resolve_remote_hosts_through_aiodns(monkeypatch: pytest.MonkeyPatch) -> None:
    queried: list[str] = []

    class _DNSResolver:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def getaddrinfo(self, host: str, **kwargs: Any) -> Any:
            queried.append(host)
            return types.SimpleNamespace(nodes=[])

    fake_aiodns = types.SimpleNamespace(DNSResolver=_DNSResolver, error=types.SimpleNamespace(DNSError=OSError))
    monkeypatch.setattr(aiohttp.resolver, "aiodns", fake_aiodns)
    resolver = aiohttp.resolver.AsyncResolver(nameservers=["127.0.0.1"])

    with pytest.raises(OSError, match="tests must not resolve"):
        await resolver.resolve("cord-mcp.invalid", 443)
    assert queried == []
