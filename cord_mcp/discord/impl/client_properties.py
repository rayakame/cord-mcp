# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Browser-shaped client properties for Discord user tokens.

Discord's anti-abuse systems compare the ``User-Agent``, ``X-Super-Properties``
and IDENTIFY properties. User tokens that look like a plain library are more
likely to be flagged, so user-token connections impersonate a Chrome web client
and keep all three in sync.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import time
import typing
import uuid
from dataclasses import dataclass
from pathlib import Path

import aiohttp

__all__: typing.Sequence[str] = ("ClientProperties", "get_client_properties")

_BUILD_NUMBER_URL: typing.Final[str] = "https://discord.com/login"
_BUILD_NUMBER_REGEX: typing.Final[re.Pattern[str]] = re.compile(r'"BUILD_NUMBER":\s*"(\d+)"')
_CHROME_VERSION_URL: typing.Final[str] = (
    "https://versionhistory.googleapis.com/v1/chrome/platforms/win64/channels/stable/versions?page_size=1"
)
_FALLBACK_BUILD_NUMBER: typing.Final[int] = 684_718
_FALLBACK_BROWSER_VERSION: typing.Final[int] = 142
_LAUNCH_SIGNATURE_BITS: typing.Final[int] = 0x801010081008002081004001000800
_REQUEST_TIMEOUT: typing.Final[float] = 3.0

_LOGGER = logging.getLogger(__name__)
_CACHE_TTL: typing.Final[float] = 6 * 60 * 60


@dataclass(slots=True, frozen=True)
class ClientProperties:
    """Headers and IDENTIFY properties for a user-token connection."""

    user_agent: str
    encoded_super_properties: str
    gateway_properties: dict[str, typing.Any]
    client_hints: dict[str, str]
    installation_id: str
    build_number: int
    browser_version: int


_data_dir: Path | None = None
_cached: ClientProperties | None = None
_cached_at: float = 0.0
_lock: asyncio.Lock | None = None
_lock_loop: asyncio.AbstractEventLoop | None = None


def _env_int(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _format_user_agent(browser_version: int) -> str:
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{browser_version}.0.0.0 Safari/537.36"
    )


def _launch_signature() -> str:
    return str(uuid.UUID(int=uuid.uuid4().int & ~_LAUNCH_SIGNATURE_BITS))


def set_data_dir(path: Path | None) -> None:
    """Use a caller-provided data directory for persistent client state."""
    global _data_dir
    _data_dir = path


def _installation_id() -> str:
    data_home = os.environ.get("XDG_DATA_HOME")
    path = _data_dir or ((Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share") / "cord-mcp")
    file = path / "installation_id"
    try:
        existing = file.read_text(encoding="ascii").strip()
    except OSError, UnicodeDecodeError:
        existing = ""
    if existing:
        return existing

    installation_id = f"{int(time.time() * 1000)}.{uuid.uuid4().hex}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        temp = file.with_suffix(".tmp")
        temp.write_text(installation_id, encoding="ascii")
        temp.chmod(0o600)
        temp.replace(file)
    except OSError:
        pass
    return installation_id


def _build(build_number: int, browser_version: int) -> ClientProperties:
    user_agent = _format_user_agent(browser_version)
    installation_id = _installation_id()
    properties: dict[str, typing.Any] = {
        "os": "Windows",
        "browser": "Chrome",
        "device": "",
        "system_locale": "en-US",
        "browser_user_agent": user_agent,
        "browser_version": f"{browser_version}.0.0.0",
        "os_version": "10",
        "referrer": "",
        "referring_domain": "",
        "referrer_current": "",
        "referring_domain_current": "",
        "release_channel": "stable",
        "client_build_number": build_number,
        "client_event_source": None,
        "has_client_mods": False,
        "client_launch_id": str(uuid.uuid4()),
        "client_app_state": "unfocused",
        "client_heartbeat_session_id": str(uuid.uuid4()),
        "launch_signature": _launch_signature(),
        "installation_id": installation_id,
    }
    encoded = base64.b64encode(json.dumps(properties, separators=(",", ":")).encode("ascii")).decode("ascii")
    gateway_properties = {
        **properties,
        "is_fast_connect": False,
        "gateway_connect_reasons": "AppSkeleton",
    }
    brand_version = str(browser_version)
    client_hints = {
        "Priority": "u=0, i",
        "Sec-CH-UA": f'"Chromium";v="{brand_version}", "Google Chrome";v="{brand_version}", "Not:A-Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
    }
    return ClientProperties(
        user_agent=user_agent,
        encoded_super_properties=encoded,
        gateway_properties=gateway_properties,
        client_hints=client_hints,
        installation_id=installation_id,
        build_number=build_number,
        browser_version=browser_version,
    )


async def _scrape_build_number(session: aiohttp.ClientSession) -> int:
    async with session.get(_BUILD_NUMBER_URL) as response:
        response.raise_for_status()
        text = await response.text()
    match = _BUILD_NUMBER_REGEX.search(text)
    if match is None:
        msg = "Discord build number not found in login page"
        raise ValueError(msg)
    return int(match.group(1))


async def _scrape_browser_version(session: aiohttp.ClientSession) -> int:
    async with session.get(_CHROME_VERSION_URL) as response:
        response.raise_for_status()
        payload = await response.json()
    return int(str(payload["versions"][0]["version"]).split(".")[0])


async def _fetch_values() -> tuple[int | None, int | None]:
    browser_version = _env_int("CORD_MCP_CLIENT_BROWSER_VERSION")
    build_number = _env_int("CORD_MCP_CLIENT_BUILD_NUMBER")
    if browser_version is not None and build_number is not None:
        return build_number, browser_version
    if os.environ.get("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}:
        return (
            build_number or _FALLBACK_BUILD_NUMBER,
            browser_version or _FALLBACK_BROWSER_VERSION,
        )

    timeout = aiohttp.ClientTimeout(total=_REQUEST_TIMEOUT)
    async with aiohttp.ClientSession(
        timeout=timeout, headers={"User-Agent": _format_user_agent(browser_version or _FALLBACK_BROWSER_VERSION)}
    ) as session:
        results = await asyncio.gather(
            _scrape_build_number(session),
            _scrape_browser_version(session),
            return_exceptions=True,
        )

    if build_number is None and isinstance(results[0], int):
        build_number = results[0]
    if browser_version is None and isinstance(results[1], int):
        browser_version = results[1]
    return build_number, browser_version


async def get_client_properties() -> ClientProperties:
    """Return process-wide browser client properties, scraping them once when possible."""
    global _cached, _cached_at, _lock, _lock_loop
    if _cached is not None and time.monotonic() - _cached_at < _CACHE_TTL:
        return _cached

    loop = asyncio.get_running_loop()
    if _lock is None or _lock_loop is not loop:
        _lock = asyncio.Lock()
        _lock_loop = loop
    async with _lock:
        if _cached is None or time.monotonic() - _cached_at >= _CACHE_TTL:
            previous = _cached
            build_number, browser_version = await _fetch_values()
            total_failure = build_number is None and browser_version is None
            if build_number is None:
                build_number = previous.build_number if previous is not None else _FALLBACK_BUILD_NUMBER
                _LOGGER.warning("could not scrape the Discord client build number, using %s", build_number)
            if browser_version is None:
                browser_version = previous.browser_version if previous is not None else _FALLBACK_BROWSER_VERSION
                _LOGGER.warning("could not scrape the Chrome version, using %s", browser_version)
            if (
                previous is not None
                and previous.build_number == build_number
                and previous.browser_version == browser_version
            ):
                _cached_at = time.monotonic() - (_CACHE_TTL - 300 if total_failure else 0)
            else:
                _cached = _build(build_number, browser_version)
                _cached_at = time.monotonic() - (_CACHE_TTL - 300 if total_failure else 0)
    assert _cached is not None
    return _cached
