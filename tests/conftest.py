from __future__ import annotations

import os
import socket
from typing import Any

import pytest

# Keep token auto-detection and client fingerprint scraping off the network in tests.
os.environ["CORD_MCP_CLIENT_PROPERTIES_OFFLINE"] = "1"

_LOCAL_HOSTS = frozenset({None, "", "localhost", "127.0.0.1", "::1", "0.0.0.0", "::"})


@pytest.fixture(autouse=True)
def _no_remote_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    real_getaddrinfo = socket.getaddrinfo

    def _local_only(host: Any, *args: Any, **kwargs: Any) -> Any:
        name = host.decode() if isinstance(host, bytes) else host
        if name not in _LOCAL_HOSTS:
            msg = f"tests must not resolve {name!r}"
            raise OSError(msg)
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", _local_only)
