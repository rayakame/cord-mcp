from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from cord_mcp import token as token_module
from cord_mcp.discord import errors
from cord_mcp.discord.applications import TokenType
from cord_mcp.discord.impl import client_properties
from cord_mcp.discord.impl.rest import RESTApp, RESTClientImpl

_USER_PAYLOAD = {"id": "80351110224678912", "username": "nelly", "discriminator": "0", "avatar": None}


@dataclass
class FakeDiscord:
    url: str
    requests: list[dict[str, str]] = field(default_factory=list)
    responses: dict[str, list[web.StreamResponse]] = field(default_factory=dict)
    delay: float = 0.0

    def respond(self, form: str, *responses: web.StreamResponse) -> None:
        self.responses.setdefault(form, []).extend(responses)

    @property
    def forms(self) -> list[str]:
        return [_form(request["Authorization"]) for request in self.requests]


def _form(authorization: str) -> str:
    scheme, _, _ = authorization.partition(" ")
    return scheme if scheme in ("Bot", "Bearer") else "User"


def _ok(*, bot: bool = False) -> web.Response:
    return web.json_response({**_USER_PAYLOAD, "bot": bot})


def _status(status: int, payload: dict[str, Any] | None = None) -> web.Response:
    return web.json_response(payload or {"message": f"{status}", "code": 0}, status=status)


@pytest.fixture
async def properties(monkeypatch: pytest.MonkeyPatch) -> client_properties.ClientProperties:
    # Built while CORD_MCP_CLIENT_PROPERTIES_OFFLINE is still set, so nothing is scraped.
    props = await client_properties.get_client_properties()

    async def _fixed() -> client_properties.ClientProperties:
        return props

    monkeypatch.setattr(client_properties, "get_client_properties", _fixed)
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)
    return props


@pytest.fixture
async def discord(properties: client_properties.ClientProperties) -> AsyncIterator[FakeDiscord]:
    fake: FakeDiscord | None = None

    async def _users_me(request: web.Request) -> web.StreamResponse:
        assert fake is not None
        fake.requests.append(dict(request.headers))
        if fake.delay:
            await asyncio.sleep(fake.delay)
        queue = fake.responses.get(_form(request.headers["Authorization"]), [])
        return queue.pop(0) if queue else _status(401)

    app = web.Application()
    app.router.add_get("/api/v10/users/@me", _users_me)
    server = TestServer(app, host="127.0.0.1")
    await server.start_server()
    fake = FakeDiscord(url=str(server.make_url("/api/v10")))
    try:
        yield fake
    finally:
        await server.close()


async def _resolve(fake: FakeDiscord, token: str, *, budget: float = 5.0) -> token_module.ResolvedTokenType:
    return await token_module.resolve_token_type(token, "auto", budget=budget, rest_url=fake.url)


async def test_resolve_token_type_when_configured() -> None:
    assert await token_module.resolve_token_type("token", "bot") == "bot"
    assert await token_module.resolve_token_type("token", "user") == "user"
    assert await token_module.resolve_token_type("token", "bearer") == "bearer"


async def test_resolve_token_type_skips_probe_in_offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "1")
    unreachable = "http://127.0.0.1:9/api/v10"
    assert token_module.detection_disabled() is True
    assert await token_module.resolve_token_type("a.b.c", "auto", rest_url=unreachable) == "bot"
    assert await token_module.resolve_token_type("opaque", "auto", rest_url=unreachable) == "bearer"


def test_detection_is_enabled_without_the_offline_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)
    assert token_module.detection_disabled() is False


async def test_bot_token_is_detected_with_one_bot_shaped_request(discord: FakeDiscord) -> None:
    discord.respond("Bot", _ok(bot=True))

    assert await _resolve(discord, "a.b.c") == "bot"

    assert discord.forms == ["Bot"]
    request = discord.requests[0]
    assert request["Authorization"] == "Bot a.b.c"
    assert request["User-Agent"].startswith("DiscordBot (")
    assert "X-Super-Properties" not in request


async def test_user_token_is_probed_with_the_session_headers_after_a_bot_401(
    discord: FakeDiscord, properties: client_properties.ClientProperties
) -> None:
    discord.respond("User", _ok())

    assert await _resolve(discord, "a.b.c") == "user"

    assert discord.forms == ["Bot", "User"]
    user_request = discord.requests[1]
    assert user_request["Authorization"] == "a.b.c"
    for name, value in properties.http_headers.items():
        assert user_request[name] == value


async def test_dotless_tokens_are_only_probed_as_bearer(discord: FakeDiscord) -> None:
    discord.respond("Bearer", _ok())

    assert await _resolve(discord, "opaque") == "bearer"

    assert discord.forms == ["Bearer"]
    assert discord.requests[0]["Authorization"] == "Bearer opaque"


async def test_rejected_token_is_reported_as_rejected(discord: FakeDiscord) -> None:
    with pytest.raises(token_module.TokenResolutionError, match="rejected") as exc_info:
        await _resolve(discord, "a.b.c")

    assert exc_info.value.rejected is True
    assert discord.forms == ["Bot", "User"]


async def test_transient_server_error_is_retried(discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("Bot", _status(503), _ok(bot=True))

    assert await _resolve(discord, "a.b.c") == "bot"
    assert discord.forms == ["Bot", "Bot"]


@pytest.mark.parametrize("status", [403, 500])
async def test_non_401_failure_on_the_bot_attempt_is_inconclusive(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("Bot", *(_status(status) for _ in range(4)))

    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await _resolve(discord, "a.b.c")

    assert exc_info.value.rejected is False
    assert "User" not in discord.forms
    assert str(status) in str(exc_info.value)


async def test_rate_limit_ends_the_probe_without_waiting(discord: FakeDiscord) -> None:
    discord.respond(
        "Bot",
        web.json_response(
            {"message": "You are being rate limited.", "retry_after": 9.0, "global": False},
            status=429,
            headers={"X-RateLimit-Scope": "user"},
        ),
    )

    loop = asyncio.get_running_loop()
    started = loop.time()
    with pytest.raises(token_module.TokenResolutionError, match="rate limited") as exc_info:
        await _resolve(discord, "a.b.c", budget=8.0)

    assert loop.time() - started < 2.0
    assert exc_info.value.rejected is False
    assert discord.forms == ["Bot"]


async def test_probe_budget_ends_in_a_clear_error(discord: FakeDiscord) -> None:
    discord.delay = 5.0

    with pytest.raises(token_module.TokenResolutionError, match=r"0\.2s") as exc_info:
        await _resolve(discord, "a.b.c", budget=0.2)

    assert "TimeoutError" in str(exc_info.value)
    assert exc_info.value.rejected is False


async def test_unreachable_discord_is_inconclusive(
    properties: client_properties.ClientProperties, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with pytest.raises(token_module.TokenResolutionError, match="Could not detect") as exc_info:
        await token_module.resolve_token_type("a.b.c", "auto", budget=5.0, rest_url=f"http://127.0.0.1:{port}/api/v10")

    assert exc_info.value.rejected is False


async def test_probe_without_retries_sends_one_request_per_try(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("Bot", _status(503), _ok(bot=True))

    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await token_module.resolve_token_type("a.b.c", "auto", budget=5.0, rest_url=discord.url, max_retries=0)

    assert exc_info.value.rejected is False
    assert discord.forms == ["Bot"]


async def test_rejected_bearer_advice_holds_for_serve_and_check_token(discord: FakeDiscord) -> None:
    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await _resolve(discord, "opaque")

    message = str(exc_info.value)
    assert exc_info.value.rejected is True
    assert "identify" in message
    assert "check-token" in message
    assert "--token-type bearer" in message


async def test_confirm_user_token_accepts_a_user_token(discord: FakeDiscord) -> None:
    discord.respond("User", _ok())

    await token_module.confirm_user_token("a.b.c", _unauthorized(), budget=5.0, rest_url=discord.url)

    assert discord.forms == ["User"]


async def test_confirm_user_token_reports_a_token_rejected_in_both_forms(discord: FakeDiscord) -> None:
    bot_error = _unauthorized()

    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await token_module.confirm_user_token("a.b.c", bot_error, budget=5.0, rest_url=discord.url)

    assert exc_info.value.rejected is True
    assert "as a bot token" in str(exc_info.value)
    assert "as a user token" in str(exc_info.value)
    assert exc_info.value.__cause__ is bot_error


async def test_confirm_user_token_names_the_failed_user_check(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("User", *(_status(502) for _ in range(4)))

    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await token_module.confirm_user_token("a.b.c", _unauthorized(), budget=5.0, rest_url=discord.url)

    message = str(exc_info.value)
    assert exc_info.value.rejected is False
    assert "rejected the token as a bot token" in message
    assert "502" in message
    assert "--token-type user" in message


async def test_confirm_user_token_retries_a_server_error_once(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("User", *(_status(500) for _ in range(4)))

    with pytest.raises(token_module.TokenResolutionError, match="500"):
        await token_module.confirm_user_token("a.b.c", _unauthorized(), budget=8.0, rest_url=discord.url)

    assert discord.forms == ["User", "User"]


async def test_confirm_user_token_stays_within_its_budget(discord: FakeDiscord) -> None:
    discord.delay = 5.0

    with pytest.raises(token_module.TokenResolutionError, match=r"0\.2s") as exc_info:
        await token_module.confirm_user_token("a.b.c", _unauthorized(), budget=0.2, rest_url=discord.url)

    assert exc_info.value.rejected is False


@dataclass
class _Opened:
    token_type: str
    app: RESTApp
    client: RESTClientImpl


@dataclass
class _Opener:
    url: str
    opened: list[_Opened] = field(default_factory=list)

    async def __call__(self, token_type: token_module.ResolvedTokenType) -> tuple[RESTApp, RESTClientImpl]:
        app = RESTApp(url=self.url)
        await app.start()
        client = app.acquire("a.b.c" if token_type != "bearer" else "opaque", TokenType(token_type.title()))
        client.start()
        self.opened.append(_Opened(token_type, app, client))
        return app, client


async def _detect(
    fake: FakeDiscord, configured: token_module.TokenTypeSetting = "auto", *, token: str = "a.b.c", budget: float = 5.0
) -> tuple[token_module.DetectedClient, _Opener]:
    opener = _Opener(fake.url)
    detected = await token_module.open_detected_client(token, configured, opener, budget=budget, rest_url=fake.url)
    return detected, opener


async def _close(detected: token_module.DetectedClient) -> None:
    await detected.client.close()
    await detected.rest_app.close()


async def test_detected_bot_token_costs_one_bot_request(discord: FakeDiscord) -> None:
    discord.respond("Bot", _ok(bot=True))

    detected, opener = await _detect(discord)
    try:
        assert detected.token_type == "bot"
        assert detected.user is not None
        assert detected.error is None
        assert detected.unconfirmed is None
        assert detected.client is opener.opened[0].client
        assert discord.forms == ["Bot"]
    finally:
        await _close(detected)


async def test_detection_switches_to_the_user_client_after_a_bot_401(discord: FakeDiscord) -> None:
    discord.respond("User", _ok())

    detected, opener = await _detect(discord)
    try:
        assert detected.token_type == "user"
        assert detected.user is not None
        assert detected.unconfirmed is None
        assert [o.token_type for o in opener.opened] == ["bot", "user"]
        assert detected.client is opener.opened[1].client
        assert not opener.opened[0].client.is_alive
        assert discord.forms == ["Bot", "User"]
    finally:
        await _close(detected)


async def test_detection_fails_when_both_forms_are_rejected(discord: FakeDiscord) -> None:
    with pytest.raises(token_module.TokenResolutionError) as exc_info:
        await _detect(discord)

    assert exc_info.value.rejected is True
    assert "as a bot token" in str(exc_info.value)
    assert discord.forms == ["Bot", "User"]


async def test_detection_assumes_user_when_only_the_user_check_fails(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("User", *(_status(503) for _ in range(4)))

    detected, opener = await _detect(discord)
    try:
        assert detected.token_type == "user"
        assert detected.user is None
        assert detected.unconfirmed is not None
        assert detected.unconfirmed.rejected is False
        assert "--token-type user" in str(detected.unconfirmed)
        assert not opener.opened[0].client.is_alive
        assert detected.client.is_alive
    finally:
        await _close(detected)


async def test_detection_checks_the_user_form_like_the_gateway_check(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("User", *(_status(500) for _ in range(4)))

    detected, _ = await _detect(discord)
    try:
        assert detected.unconfirmed is not None
        assert "500" in str(detected.unconfirmed)
        assert discord.forms == ["Bot", "User", "User"]
    finally:
        await _close(detected)


async def test_detection_keeps_the_user_found_by_the_user_check(discord: FakeDiscord) -> None:
    discord.respond("User", _ok())

    detected, opener = await _detect(discord)
    try:
        assert detected.token_type == "user"
        assert detected.user is not None
        assert detected.unconfirmed is None
        assert [opened.token_type for opened in opener.opened] == ["bot", "user"]
        assert discord.forms == ["Bot", "User"]
    finally:
        await _close(detected)


async def test_detection_keeps_the_bot_client_when_the_bot_attempt_is_inconclusive(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("Bot", *(_status(500) for _ in range(4)))

    detected, _ = await _detect(discord)
    try:
        assert detected.token_type == "bot"
        assert detected.user is None
        assert isinstance(detected.error, errors.InternalServerError)
        assert detected.unconfirmed is not None
        assert "User" not in discord.forms
    finally:
        await _close(detected)


@pytest.mark.parametrize(("status", "rejected"), [(401, True), (503, False)])
async def test_dotless_token_detection_only_tries_bearer(
    discord: FakeDiscord, monkeypatch: pytest.MonkeyPatch, status: int, rejected: bool
) -> None:
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    discord.respond("Bearer", *(_status(status) for _ in range(4)))

    if rejected:
        with pytest.raises(token_module.TokenResolutionError) as exc_info:
            await _detect(discord, token="opaque")
        assert exc_info.value.rejected is True
    else:
        detected, _ = await _detect(discord, token="opaque")
        assert detected.token_type == "bearer"
        assert detected.unconfirmed is not None
        await _close(detected)
    assert set(discord.forms) == {"Bearer"}


async def test_dotless_token_detection_stays_within_its_budget(discord: FakeDiscord) -> None:
    discord.delay = 5.0

    detected, _ = await _detect(discord, token="opaque", budget=0.2)
    try:
        assert detected.token_type == "bearer"
        assert detected.unconfirmed is not None
        assert "0.2s" in str(detected.unconfirmed)
    finally:
        await _close(detected)


async def test_explicit_type_is_fetched_once_and_never_switched(discord: FakeDiscord) -> None:
    detected, opener = await _detect(discord, "bot")
    try:
        assert detected.token_type == "bot"
        assert isinstance(detected.error, errors.UnauthorizedError)
        assert detected.unconfirmed is None
        assert len(opener.opened) == 1
        assert discord.forms == ["Bot"]
    finally:
        await _close(detected)


def _unauthorized() -> errors.UnauthorizedError:
    return errors.UnauthorizedError("http://127.0.0.1/api/v10/gateway/bot", {}, b"", "401: Unauthorized")


def test_fallback_token_type_follows_the_token_shape() -> None:
    assert token_module.fallback_token_type("a.b.c") == "bot"
    assert token_module.fallback_token_type("opaque") == "bearer"


_real_sleep = asyncio.sleep


async def _no_sleep(_delay: float, *_args: Any) -> None:
    await _real_sleep(0)
