from __future__ import annotations

import asyncio
import base64
import json
import os
import stat
import threading
import time
import types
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
    assert properties.http_headers["Sec-CH-UA-Mobile"] == "?0"
    assert properties.installation_id == decoded["installation_id"]


def test_build_produces_browser_request_headers(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", tmp_path)
    monkeypatch.setattr(client_properties, "_local_timezone", lambda: "Europe/Berlin")

    properties = client_properties._build(1234, 142)

    assert dict(properties.http_headers) == {
        "User-Agent": properties.user_agent,
        "X-Super-Properties": properties.encoded_super_properties,
        "X-Discord-Locale": "en-US",
        "X-Discord-Timezone": "Europe/Berlin",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://discord.com/channels/@me",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "X-Installation-ID": properties.installation_id,
        "Priority": "u=1, i",
        "Sec-CH-UA": '"Chromium";v="142", "Google Chrome";v="142", "Not:A-Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
    }


def test_launch_signature_clears_mod_bits() -> None:
    signature = uuid.UUID(client_properties._launch_signature())

    assert signature.int & client_properties._LAUNCH_SIGNATURE_BITS == 0


def test_installation_id_file_is_created_private_under_a_unique_name(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", tmp_path)
    real_open = os.open
    opened: list[tuple[str, int, int]] = []

    def recording_open(path, flags, mode=0o777, *args, **kwargs):
        if os.path.dirname(os.fspath(path)) == str(tmp_path):
            opened.append((os.fspath(path), flags, mode))
        return real_open(path, flags, mode, *args, **kwargs)

    monkeypatch.setattr(client_properties.os, "open", recording_open)
    previous_umask = os.umask(0)
    try:
        installation_id = client_properties._installation_id()
    finally:
        os.umask(previous_umask)

    [(path, flags, mode)] = opened
    assert os.path.basename(path) != "installation_id.tmp"
    assert flags & (os.O_CREAT | os.O_EXCL | os.O_WRONLY) == os.O_CREAT | os.O_EXCL | os.O_WRONLY
    assert mode == 0o600
    assert (tmp_path / "installation_id").read_text() == installation_id
    assert stat.S_IMODE((tmp_path / "installation_id").stat().st_mode) == 0o600
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["installation_id"]


def test_installation_id_is_saved_when_the_old_temp_name_is_taken(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", tmp_path)
    (tmp_path / "installation_id.tmp").mkdir()

    installation_id = client_properties._installation_id()

    assert (tmp_path / "installation_id").read_text() == installation_id


@pytest.mark.parametrize("failing", ["write", "replace"])
def test_write_private_removes_its_temp_file_on_failure(monkeypatch, tmp_path, failing) -> None:
    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(client_properties.os, failing, fail)

    with pytest.raises(OSError, match="disk full"):
        client_properties._write_private(tmp_path / "installation_id", "value")

    assert list(tmp_path.iterdir()) == []


def test_installation_id_is_stable(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(client_properties, "_data_dir", None)

    first = client_properties._installation_id()
    second = client_properties._installation_id()

    assert first == second
    assert (tmp_path / "cord-mcp" / "installation_id").read_text() == first


def _decoded(properties: client_properties.ClientProperties) -> dict[str, Any]:
    return json.loads(base64.b64decode(properties.encoded_super_properties))


def test_launch_scoped_fields_are_generated_once_per_process(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", tmp_path)

    first = _decoded(client_properties._build(1234, 142))
    second = _decoded(client_properties._build(5678, 143))

    for field in ("client_launch_id", "client_heartbeat_session_id", "launch_signature"):
        assert first[field] == second[field]
    assert second["client_build_number"] == 5678


class TestGetClientProperties:
    @pytest.fixture(autouse=True)
    def fresh_state(self, monkeypatch, tmp_path):
        monkeypatch.setattr(client_properties, "_data_dir", tmp_path)
        monkeypatch.setattr(client_properties, "_cached", None)
        monkeypatch.setattr(client_properties, "_retry_at", None)
        monkeypatch.setattr(client_properties, "_refresh_task", None)

    @pytest.fixture
    def clock(self, monkeypatch):
        clock = types.SimpleNamespace(now=1000.0)
        fake_time = types.SimpleNamespace(monotonic=lambda: clock.now, time=time.time)
        monkeypatch.setattr(client_properties, "time", fake_time)
        return clock

    @pytest.fixture
    def fetch(self, monkeypatch):
        results: list[tuple[int | None, int | None]] = []
        calls: list[None] = []

        async def fetch_values() -> tuple[int | None, int | None]:
            calls.append(None)
            return results.pop(0)

        monkeypatch.setattr(client_properties, "_fetch_values", fetch_values)
        return types.SimpleNamespace(results=results, calls=calls)

    async def test_a_caller_that_gives_up_does_not_cancel_the_scrape(self, monkeypatch) -> None:
        calls: list[None] = []
        scraped = asyncio.Event()

        async def held_fetch_values() -> tuple[int | None, int | None]:
            calls.append(None)
            await scraped.wait()
            return 1234, 142

        monkeypatch.setattr(client_properties, "_fetch_values", held_fetch_values)

        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await client_properties.get_client_properties()
        refresh = client_properties._refresh_task
        assert refresh is not None
        assert not refresh.done()
        scraped.set()
        async with asyncio.timeout(5):
            await refresh

        assert client_properties._cached is not None
        assert client_properties._cached.build_number == 1234
        assert (await client_properties.get_client_properties()).build_number == 1234
        assert len(calls) == 1

    async def test_scraped_values_stay_fixed_for_the_process(self, clock, fetch) -> None:
        fetch.results.append((1234, 142))

        first = await client_properties.get_client_properties()
        clock.now += 7 * 60 * 60
        second = await client_properties.get_client_properties()

        assert second is first
        assert len(fetch.calls) == 1
        assert first.build_number == 1234

    async def test_offline_values_stay_fixed_for_the_process(self, monkeypatch, clock) -> None:
        monkeypatch.setenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "1")
        monkeypatch.delenv("CORD_MCP_CLIENT_BUILD_NUMBER", raising=False)
        monkeypatch.delenv("CORD_MCP_CLIENT_BROWSER_VERSION", raising=False)

        first = await client_properties.get_client_properties()
        clock.now += 7 * 60 * 60

        assert await client_properties.get_client_properties() is first

    async def test_total_failure_is_retried_at_most_every_five_minutes(self, clock, fetch) -> None:
        fetch.results.extend([(None, None), (None, None), (1234, 142)])

        fallback = await client_properties.get_client_properties()
        clock.now += 299
        assert await client_properties.get_client_properties() is fallback
        assert len(fetch.calls) == 1

        clock.now += 2
        assert await client_properties.get_client_properties() is fallback
        assert len(fetch.calls) == 2

        clock.now += 301
        scraped = await client_properties.get_client_properties()
        clock.now += 7 * 60 * 60
        assert await client_properties.get_client_properties() is scraped
        assert len(fetch.calls) == 3

        assert fallback.build_number == client_properties._FALLBACK_BUILD_NUMBER
        assert scraped.build_number == 1234
        assert _decoded(scraped)["client_launch_id"] == _decoded(fallback)["client_launch_id"]

    async def test_partial_failure_keeps_scraped_value_fixed(self, clock, fetch) -> None:
        fetch.results.append((1234, None))

        first = await client_properties.get_client_properties()
        clock.now += 7 * 60 * 60

        assert await client_properties.get_client_properties() is first
        assert first.browser_version == client_properties._FALLBACK_BROWSER_VERSION
        assert len(fetch.calls) == 1

    async def test_keeps_previous_on_scrape_failure(self, monkeypatch, clock, fetch) -> None:
        previous = client_properties._build(1234, 142)
        monkeypatch.setattr(client_properties, "_cached", previous)
        monkeypatch.setattr(client_properties, "_retry_at", clock.now)
        fetch.results.append((None, None))

        assert await client_properties.get_client_properties() is previous

    async def test_concurrent_first_callers_share_one_scrape_and_build(self, monkeypatch) -> None:
        scrapes: list[None] = []
        builds: list[None] = []
        build = client_properties._build

        async def fetch_values() -> tuple[int | None, int | None]:
            scrapes.append(None)
            await asyncio.sleep(0.01)
            return 1234, 142

        def recording_build(build_number: int, browser_version: int) -> client_properties.ClientProperties:
            builds.append(None)
            return build(build_number, browser_version)

        monkeypatch.setattr(client_properties, "_fetch_values", fetch_values)
        monkeypatch.setattr(client_properties, "_build", recording_build)

        first, second = await asyncio.gather(
            client_properties.get_client_properties(), client_properties.get_client_properties()
        )

        assert first is second
        assert len(scrapes) == 1
        assert len(builds) == 1

    async def test_builds_off_the_event_loop(self, monkeypatch, fetch) -> None:
        fetch.results.append((1234, 142))
        build = client_properties._build
        threads: list[int] = []

        def recording_build(build_number: int, browser_version: int) -> client_properties.ClientProperties:
            threads.append(threading.get_ident())
            return build(build_number, browser_version)

        monkeypatch.setattr(client_properties, "_build", recording_build)

        await client_properties.get_client_properties()

        assert threads
        assert threading.get_ident() not in threads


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


class TestLocalTimezone:
    @pytest.fixture(autouse=True)
    def isolated(self, tmp_path, monkeypatch):
        monkeypatch.setattr(client_properties, "_TIMEZONE_FILE", str(tmp_path / "timezone"))
        monkeypatch.setattr(client_properties, "_LOCALTIME_LINK", str(tmp_path / "localtime"))
        monkeypatch.delenv("TZ", raising=False)
        client_properties._local_timezone.cache_clear()
        yield tmp_path
        client_properties._local_timezone.cache_clear()

    @pytest.mark.parametrize(
        ("tz", "expected"),
        [
            ("Europe/Berlin", "Europe/Berlin"),
            ("UTC", "UTC"),
            (":Asia/Tokyo", "Asia/Tokyo"),
            (":/usr/share/zoneinfo/America/New_York", "America/New_York"),
        ],
    )
    def test_uses_tz_environment_variable(self, monkeypatch, tz, expected):
        monkeypatch.setenv("TZ", tz)

        assert client_properties._local_timezone() == expected

    @pytest.mark.parametrize("tz", ["CET-1CEST,M3.5.0,M10.5.0/3", "Europe", "../etc/passwd", "/etc/localtime"])
    def test_ignores_tz_that_is_not_a_zone_name(self, monkeypatch, isolated, tz):
        monkeypatch.setenv("TZ", tz)
        (isolated / "timezone").write_text("Europe/Paris\n")

        assert client_properties._local_timezone() == "Europe/Paris"

    def test_falls_back_to_localtime_symlink(self, isolated):
        (isolated / "timezone").write_text("not a zone\n")
        (isolated / "localtime").symlink_to("../usr/share/zoneinfo/Australia/Sydney")

        assert client_properties._local_timezone() == "Australia/Sydney"

    def test_skips_a_timezone_file_that_is_not_utf8(self, isolated):
        (isolated / "timezone").write_bytes(b"Europe/Berl\xffin\n")
        (isolated / "localtime").symlink_to("../usr/share/zoneinfo/Australia/Sydney")

        assert client_properties._local_timezone() == "Australia/Sydney"

    def test_falls_back_to_utc(self):
        assert client_properties._local_timezone() == "UTC"
