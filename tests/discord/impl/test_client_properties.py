from __future__ import annotations

import base64
import json
import uuid
from typing import Any

import pytest

from cord_mcp.discord.impl import client_properties


class FakeResponse:
    def __init__(self, *, text: str = "", payload: Any = None) -> None:
        self._text = text
        self._payload = payload

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def text(self) -> str:
        return self._text

    async def json(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse], **kwargs: Any) -> None:
        self._responses = iter(responses)

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        return next(self._responses)


def test_build_keeps_user_agent_and_super_properties_in_sync(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(client_properties, "_data_dir", None)

    properties = client_properties._build(1234, 142)
    decoded = json.loads(base64.b64decode(properties.encoded_super_properties))

    assert decoded["browser_user_agent"] == properties.user_agent
    assert decoded["browser_version"] == "142.0.0.0"
    assert decoded["client_build_number"] == 1234
    assert properties.client_hints["Sec-CH-UA-Mobile"] == "?0"
    assert properties.installation_id == decoded["installation_id"]


def test_launch_signature_clears_mod_bits() -> None:
    signature = uuid.UUID(client_properties._launch_signature())

    assert signature.int & client_properties._LAUNCH_SIGNATURE_BITS == 0


def test_installation_id_is_stable(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(client_properties, "_data_dir", None)

    first = client_properties._installation_id()
    second = client_properties._installation_id()

    assert first == second
    assert (tmp_path / "cord-mcp" / "installation_id").read_text() == first


async def test_get_client_properties_keeps_previous_on_scrape_failure(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(client_properties, "_data_dir", None)
    previous = client_properties._build(1234, 142)
    monkeypatch.setattr(client_properties, "_cached", previous)
    monkeypatch.setattr(client_properties, "_cached_at", 0.0)
    monkeypatch.setattr(client_properties, "_lock", None)
    monkeypatch.setattr(client_properties, "_lock_loop", None)

    async def _fail() -> tuple[None, None]:
        return None, None

    monkeypatch.setattr(client_properties, "_fetch_values", _fail)

    assert await client_properties.get_client_properties() is previous


async def test_scrape_build_number_and_browser_version() -> None:
    session = FakeSession(
        [
            FakeResponse(text='<script>{"BUILD_NUMBER":"12345"}</script>'),
            FakeResponse(payload={"versions": [{"version": "142.0.1.2"}]}),
        ]
    )

    assert await client_properties._scrape_build_number(session) == 12345  # type: ignore[arg-type]
    assert await client_properties._scrape_browser_version(session) == 142  # type: ignore[arg-type]


async def test_scrape_build_number_rejects_missing_value() -> None:
    session = FakeSession([FakeResponse(text="nope")])

    with pytest.raises(ValueError, match="not found"):
        await client_properties._scrape_build_number(session)  # type: ignore[arg-type]


async def test_fetch_values_honours_single_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", None)
    monkeypatch.setenv("CORD_MCP_CLIENT_BUILD_NUMBER", "777")
    monkeypatch.delenv("CORD_MCP_CLIENT_BROWSER_VERSION", raising=False)
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)
    session = FakeSession(
        [
            FakeResponse(text='{"BUILD_NUMBER":"999"}'),
            FakeResponse(payload={"versions": [{"version": "142.1.0.0"}]}),
        ]
    )
    monkeypatch.setattr(client_properties.aiohttp, "ClientSession", lambda **kwargs: session)

    assert await client_properties._fetch_values() == (777, 142)
