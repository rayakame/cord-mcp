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
import functools
import json
import logging
import os
import re
import time
import types
import typing
import uuid
import zoneinfo
from collections.abc import Iterator, Mapping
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
_SCRAPE_RETRY_INTERVAL: typing.Final[float] = 5 * 60


@dataclass(slots=True, frozen=True)
class ClientProperties:
    """Headers and IDENTIFY properties for a user-token connection."""

    user_agent: str
    encoded_super_properties: str
    gateway_properties: dict[str, typing.Any]
    http_headers: Mapping[str, str]
    installation_id: str
    build_number: int
    browser_version: int


_data_dir: Path | None = None
_cached: ClientProperties | None = None
_retry_at: float | None = None
_refresh_task: asyncio.Task[None] | None = None


_TIMEZONE_FILE: typing.Final[str] = "/etc/timezone"
_LOCALTIME_LINK: typing.Final[str] = "/etc/localtime"


def _timezone_candidates() -> Iterator[str]:
    yield os.environ.get("TZ", "").strip().removeprefix(":")
    try:
        with open(_TIMEZONE_FILE, encoding="utf-8") as file:
            yield file.read().strip()
    except OSError, UnicodeDecodeError:
        pass
    try:
        yield os.readlink(_LOCALTIME_LINK)
    except OSError:
        pass


def _as_zone_name(candidate: str) -> str | None:
    _, marker, tail = candidate.partition("/zoneinfo/")
    name = tail if marker else candidate
    try:
        zoneinfo.ZoneInfo(name)
    except ValueError, OSError, zoneinfo.ZoneInfoNotFoundError:
        return None
    return name


@functools.cache
def _local_timezone() -> str:
    # Browsers send an IANA zone name; POSIX TZ rules or file paths would stand out.
    for candidate in _timezone_candidates():
        if name := _as_zone_name(candidate):
            return name
    return "UTC"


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


@functools.cache
def _launch_ids() -> tuple[str, str, str]:
    # The web client keeps these for the whole launch; REST and IDENTIFY must report the same launch.
    return str(uuid.uuid4()), str(uuid.uuid4()), _launch_signature()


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
        _write_private(file, installation_id)
    except OSError:
        pass
    return installation_id


def _write_private(file: Path, content: str) -> None:
    temp = file.with_name(f"{file.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        try:
            os.write(fd, content.encode("ascii"))
        finally:
            os.close(fd)
        os.replace(temp, file)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _build(build_number: int, browser_version: int) -> ClientProperties:
    user_agent = _format_user_agent(browser_version)
    installation_id = _installation_id()
    client_launch_id, client_heartbeat_session_id, launch_signature = _launch_ids()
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
        "client_launch_id": client_launch_id,
        "client_app_state": "unfocused",
        "client_heartbeat_session_id": client_heartbeat_session_id,
        "launch_signature": launch_signature,
        "installation_id": installation_id,
    }
    encoded = base64.b64encode(json.dumps(properties, separators=(",", ":")).encode("ascii")).decode("ascii")
    gateway_properties = {
        **properties,
        "is_fast_connect": False,
        "gateway_connect_reasons": "AppSkeleton",
    }
    brand_version = str(browser_version)
    http_headers = {
        "User-Agent": user_agent,
        "X-Super-Properties": encoded,
        "X-Discord-Locale": "en-US",
        "X-Discord-Timezone": _local_timezone(),
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://discord.com/channels/@me",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "X-Installation-ID": installation_id,
        "Priority": "u=1, i",
        "Sec-CH-UA": f'"Chromium";v="{brand_version}", "Google Chrome";v="{brand_version}", "Not:A-Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
    }
    return ClientProperties(
        user_agent=user_agent,
        encoded_super_properties=encoded,
        gateway_properties=gateway_properties,
        http_headers=types.MappingProxyType(http_headers),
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
    """Return the process-wide browser client properties, fetched once per process.

    If neither value can be scraped, fallbacks are used and scraping is retried at most every five minutes.
    """
    global _refresh_task
    if _cached is not None and not _retry_due():
        return _cached

    loop = asyncio.get_running_loop()
    task = _refresh_task
    if task is None or task.done() or task.get_loop() is not loop:
        task = _refresh_task = loop.create_task(_refresh(), name="client properties refresh")
    # A caller that gives up (e.g. a token check's time budget) must not throw the scrape away.
    await asyncio.shield(task)
    assert _cached is not None
    return _cached


def _retry_due() -> bool:
    return _retry_at is not None and time.monotonic() >= _retry_at


async def _refresh() -> None:
    global _cached, _retry_at
    previous = _cached
    build_number, browser_version = await _fetch_values()
    total_failure = build_number is None and browser_version is None
    if build_number is None:
        build_number = previous.build_number if previous is not None else _FALLBACK_BUILD_NUMBER
        _LOGGER.warning("could not scrape the Discord client build number, using %s", build_number)
    if browser_version is None:
        browser_version = previous.browser_version if previous is not None else _FALLBACK_BROWSER_VERSION
        _LOGGER.warning("could not scrape the Chrome version, using %s", browser_version)
    if previous is None or (previous.build_number, previous.browser_version) != (build_number, browser_version):
        _cached = await asyncio.to_thread(_build, build_number, browser_version)
    _retry_at = time.monotonic() + _SCRAPE_RETRY_INTERVAL if total_failure else None
