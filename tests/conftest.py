from __future__ import annotations

import os
import socket
from typing import Any

import aiohttp.resolver
import pytest

# Keep token auto-detection and client fingerprint scraping off the network in tests.
os.environ["CORD_MCP_CLIENT_PROPERTIES_OFFLINE"] = "1"

_LOCAL_HOSTS = frozenset({None, "", "localhost", "127.0.0.1", "::1", "0.0.0.0", "::"})


def _require_local(host: Any) -> None:
    name = host.decode() if isinstance(host, bytes) else host
    if name not in _LOCAL_HOSTS:
        msg = f"tests must not resolve {name!r}"
        raise OSError(msg)


@pytest.fixture(scope="session")
def _client_state_home(tmp_path_factory: pytest.TempPathFactory) -> str:
    return str(tmp_path_factory.mktemp("xdg-data"))


@pytest.fixture(autouse=True)
def _no_real_client_state(monkeypatch: pytest.MonkeyPatch, _client_state_home: str) -> None:
    # Without a data dir, user-token client state (installation_id) would go under the real home.
    monkeypatch.setenv("XDG_DATA_HOME", _client_state_home)


@pytest.fixture(autouse=True)
def _no_remote_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    real_getaddrinfo = socket.getaddrinfo
    real_aiodns_resolve = aiohttp.resolver.AsyncResolver.resolve

    def _local_only(host: Any, *args: Any, **kwargs: Any) -> Any:
        _require_local(host)
        return real_getaddrinfo(host, *args, **kwargs)

    async def _local_only_aiodns(self: aiohttp.resolver.AsyncResolver, host: str, *args: Any, **kwargs: Any) -> Any:
        _require_local(host)
        return await real_aiodns_resolve(self, host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", _local_only)
    # With aiodns installed (the speedups extra), aiohttp resolves through it instead of getaddrinfo.
    monkeypatch.setattr(aiohttp.resolver.AsyncResolver, "resolve", _local_only_aiodns)
