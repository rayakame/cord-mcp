from __future__ import annotations

from typing import Any
from unittest import mock

import pytest

from cord_mcp import token as token_module


class FakeResponse:
    def __init__(self, status: int, payload: dict[str, Any] | None = None) -> None:
        self.status = status
        self.payload = payload or {}

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def json(self, content_type: str | None = None) -> dict[str, Any]:
        return self.payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse], **kwargs: Any) -> None:
        self._responses = iter(responses)
        self.authorizations: list[str] = []
        self.headers: dict[str, str] = kwargs.get("headers")

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def get(self, url: str, headers: dict[str, str]) -> FakeResponse:
        self.authorizations.append(headers["Authorization"])
        return next(self._responses)


@pytest.fixture
def properties(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)

    async def _get() -> Any:
        return type("Props", (), {"user_agent": "UA", "encoded_super_properties": "e30="})()

    monkeypatch.setattr(token_module, "get_client_properties", _get)


async def test_resolve_token_type_when_configured() -> None:
    assert await token_module.resolve_token_type("token", "bot") == "bot"
    assert await token_module.resolve_token_type("token", "user") == "user"
    assert await token_module.resolve_token_type("token", "bearer") == "bearer"


async def test_resolve_token_type_skips_probe_in_offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "1")
    assert await token_module.resolve_token_type("a.b.c", "auto") == "bot"


async def test_resolve_token_type_detects_dotless_bearer(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)
    session = FakeSession([FakeResponse(401), FakeResponse(200, {"bot": False})])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)

    assert await token_module.resolve_token_type("opaque", "auto") == "bearer"
    assert session.authorizations == ["Bot opaque", "Bearer opaque"]


async def test_resolve_token_type_reports_server_errors(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    session = FakeSession([FakeResponse(503), FakeResponse(503)])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)

    with pytest.raises(token_module.TokenResolutionError, match="HTTP 503"):
        await token_module.resolve_token_type("a.b.c", "auto")
    assert len(session.authorizations) == 2  # dotted tokens never try bearer


async def test_resolve_token_type_prefers_bot(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    sessions: list[FakeSession] = []

    def _session(**kwargs: Any) -> FakeSession:
        session = FakeSession([FakeResponse(200, {"bot": True})], **kwargs)
        sessions.append(session)
        return session

    monkeypatch.setattr(token_module.aiohttp, "ClientSession", _session)

    assert await token_module.resolve_token_type("a.b.c", "auto") == "bot"
    assert sessions[0].authorizations == ["Bot a.b.c"]
    assert sessions[0].headers == {"User-Agent": "UA", "X-Super-Properties": "e30="}


async def test_resolve_token_type_falls_back_to_raw_user_token(
    monkeypatch: pytest.MonkeyPatch, properties: None
) -> None:
    session = FakeSession([FakeResponse(401), FakeResponse(200, {"bot": False})])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)

    assert await token_module.resolve_token_type("a.b.c", "auto") == "user"
    assert session.authorizations == ["Bot a.b.c", "a.b.c"]


class FailingSession(FakeSession):
    async def __aenter__(self) -> FailingSession:
        raise token_module.aiohttp.ClientConnectionError("boom")


async def test_resolve_token_type_retries_after_429(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    session = FakeSession([FakeResponse(429, {"retry_after": 0}), FakeResponse(200, {"bot": False})])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)
    sleep = mock.AsyncMock()
    monkeypatch.setattr(token_module.asyncio, "sleep", sleep)

    assert await token_module.resolve_token_type("a.b.c", "auto") == "user"
    sleep.assert_awaited_once_with(0.0)


async def test_resolve_token_type_reports_long_rate_limit(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    session = FakeSession([FakeResponse(429, {"retry_after": 30})])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)
    sleep = mock.AsyncMock()
    monkeypatch.setattr(token_module.asyncio, "sleep", sleep)

    with pytest.raises(token_module.TokenResolutionError, match="rate limited"):
        await token_module.resolve_token_type("a.b.c", "auto")
    sleep.assert_not_awaited()


async def test_resolve_token_type_handles_connection_errors(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: FailingSession([]))

    with pytest.raises(token_module.TokenResolutionError, match="Could not reach Discord"):
        await token_module.resolve_token_type("a.b.c", "auto")


async def test_resolve_token_type_rejects_invalid_token(monkeypatch: pytest.MonkeyPatch, properties: None) -> None:
    session = FakeSession([FakeResponse(401), FakeResponse(401)])
    monkeypatch.setattr(token_module.aiohttp, "ClientSession", lambda **kwargs: session)

    with pytest.raises(token_module.TokenResolutionError, match="rejected"):
        await token_module.resolve_token_type("a.b.c", "auto")
