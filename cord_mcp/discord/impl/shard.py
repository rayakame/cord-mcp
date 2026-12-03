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
"""Single-shard implementation for the V10 event gateway for Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("GatewayShardImpl",)

import asyncio
import contextlib
import functools
import logging
import platform
import re
import sys
import typing
import urllib.parse
from compression import zstd

import aiohttp
import msgspec

from cord_mcp.discord import applications, errors, presences, serde, snowflakes, urls
from cord_mcp.discord import capabilities as capabilities_
from cord_mcp.discord import intents as intents_
from cord_mcp.discord.api import shard
from cord_mcp.discord.impl import client_properties as client_properties_impl
from cord_mcp.discord.impl import rate_limits
from cord_mcp.discord.internal import aio, data_binding, net, time, ux

if typing.TYPE_CHECKING:
    import datetime

    from aiohttp import http_websocket

    from cord_mcp.discord import channels, guilds
    from cord_mcp.discord import users as users_
    from cord_mcp.discord.api import event_factory as event_factory_
    from cord_mcp.discord.api import event_manager as event_manager_
    from cord_mcp.discord.events import base_events
    from cord_mcp.discord.impl import config

# Important attributes
_D: typing.Final[str] = sys.intern("d")
_T: typing.Final[str] = sys.intern("t")
_S: typing.Final[str] = sys.intern("s")
_OP: typing.Final[str] = sys.intern("op")

# Opcodes
_DISPATCH: typing.Final[int] = 0
_HEARTBEAT: typing.Final[int] = 1
_IDENTIFY: typing.Final[int] = 2
_GUILD_SUBSCRIPTIONS_BULK: typing.Final[int] = 37
_PRESENCE_UPDATE: typing.Final[int] = 3
_VOICE_STATE_UPDATE: typing.Final[int] = 4
_RESUME: typing.Final[int] = 6
_RECONNECT: typing.Final[int] = 7
_REQUEST_GUILD_MEMBERS: typing.Final[int] = 8
_INVALID_SESSION: typing.Final[int] = 9
_HELLO: typing.Final[int] = 10
_HEARTBEAT_ACK: typing.Final[int] = 11
_REQUEST_SOUNDBOARD_SOUNDS: typing.Final[int] = 31
_REQUEST_CHANNEL_INFO: typing.Final[int] = 43
# Special dispatches
_READY: typing.Final[str] = sys.intern("READY")
_RESUMED: typing.Final[str] = sys.intern("RESUMED")
_RATE_LIMITED: typing.Final[str] = sys.intern("RATE_LIMITED")
# User-session dispatches
_GUILD_CREATE: typing.Final[str] = sys.intern("GUILD_CREATE")
_GUILD_DELETE: typing.Final[str] = sys.intern("GUILD_DELETE")
_USER_SETTINGS_UPDATE: typing.Final[str] = sys.intern("USER_SETTINGS_UPDATE")
# If we disconnect within this period of time after starting, we should
# use an exponential backoff before restarting.
_BACKOFF_WINDOW: typing.Final[float] = 30.0
_BACKOFF_BASE: typing.Final[float] = 1.85
_BACKOFF_CAP: typing.Final[float] = 60.0
# Discord seems to invalidate sessions if I send a 1xxx, which is useless
# for invalid session and reconnect messages where I want to be able to
# resume.
_RESUME_CLOSE_CODE: typing.Final[int] = 3_000
# Per-shard sending rate-limit
_TOTAL_RATELIMIT: typing.Final[tuple[float, int]] = (60.0, 120)
# Rate-limit for non-priority packages.
# This is done to always allow for HEARTBEAT packages
# to get around (leaving 3 slots for it).
_NON_PRIORITY_RATELIMIT: typing.Final[tuple[float, int]] = (60.0, 117)
# Close codes which don't invalidate the current session.
_RECONNECTABLE_CLOSE_CODES: frozenset[errors.ShardCloseCode] = frozenset(
    (
        errors.ShardCloseCode.UNKNOWN_ERROR,
        errors.ShardCloseCode.DECODE_ERROR,
        errors.ShardCloseCode.INVALID_SEQ,
        errors.ShardCloseCode.SESSION_TIMEOUT,
        errors.ShardCloseCode.RATE_LIMITED,
    )
)
# Default value used by the client
_CUSTOM_STATUS_NAME = "Custom Status"
# The gateway closes the connection for payloads over 4096 bytes; this leaves room for the op/d envelope.
_GUILD_SUBSCRIPTIONS_MAX_SIZE: typing.Final[int] = 4_000
_GUILD_SUBSCRIPTIONS_INTERVAL: typing.Final[float] = 0.2
_GUILD_SUBSCRIPTIONS_MAX_RETRIES: typing.Final[int] = 3
_GUILD_SUBSCRIPTIONS_RETRY_DELAY: typing.Final[float] = 1.0
_USER_SETTINGS_STATUSES: typing.Final[typing.Mapping[str, presences.Status]] = {
    "online": presences.Status.ONLINE,
    "idle": presences.Status.IDLE,
    "dnd": presences.Status.DO_NOT_DISTURB,
    "invisible": presences.Status.OFFLINE,
}


class _DisconnectedError(Exception):
    """Raised into queued payloads when the connection drops."""


_AUTH_TOKEN_REGEX: typing.Final[re.Pattern[bytes]] = re.compile(rb'("auth_token"\s*:\s*")[^"]+(")')


def _release(future: asyncio.Future[None]) -> None:
    if not future.done():
        future.set_result(None)


def _log_filterer(token: bytes) -> typing.Callable[[bytes], bytes]:
    def filterer(entry: bytes) -> bytes:
        entry = entry.replace(token, b"**REDACTED TOKEN**")
        return _AUTH_TOKEN_REGEX.sub(rb"\1**REDACTED TOKEN**\2", entry)

    return filterer


@typing.final
class _GatewayTransport:
    """Internal component to handle lower-level communication logic.

    This includes translating aiohttp error conditions to hikari ones,
    handling inbound zstd-stream packets, creating the websocket and client session,
    and ensuring all resources are freed deterministically where possible.

    Payload logging is also performed here.
    """

    __slots__ = ("_dumps", "_exit_stack", "_inflator", "_loads", "_log_filterer", "_logger", "_sent_close", "_ws")

    def __init__(
        self,
        *,
        ws: aiohttp.ClientWebSocketResponse[typing.Literal[False]],
        exit_stack: contextlib.AsyncExitStack,
        logger: logging.Logger,
        log_filterer: typing.Callable[[bytes], bytes],
        dumps: data_binding.JSONEncoder,
        loads: data_binding.JSONDecoder,
    ) -> None:
        self._logger = logger
        self._log_filterer = log_filterer
        self._exit_stack = exit_stack
        self._sent_close = False
        self._ws = ws
        self._loads = loads
        self._dumps = dumps
        self._inflator = zstd.ZstdDecompressor()

    async def send_close(self, *, code: int, message: bytes) -> None:
        if self._sent_close:
            return

        self._sent_close = True
        self._logger.debug("sending close frame with code %s and message %s", code, message)
        try:
            async with asyncio.timeout(5):
                await self._ws.close(code=code, message=message)

        except TimeoutError:
            self._logger.debug("failed to send close frame in time, probably connection issues")

        finally:
            await self._exit_stack.aclose()

    async def receive_json(self) -> data_binding.JSONObject:
        pl = await self._receive_and_check()

        if self._logger.isEnabledFor(ux.TRACE):
            filtered = self._log_filterer(pl)
            self._logger.log(ux.TRACE, "received payload with size %s\n    %s", len(pl), filtered)

        val = self._loads(pl)
        assert isinstance(val, dict)
        return typing.cast("data_binding.JSONObject", val)

    async def send_json(self, data: data_binding.JSONObject) -> None:
        pl = self._dumps(data)
        if self._logger.isEnabledFor(ux.TRACE):
            filtered = self._log_filterer(pl)
            self._logger.log(ux.TRACE, "sending payload with size %s\n    %s", len(pl), filtered)

        await self._ws.send_bytes(pl)

    def _handle_other_message(self, message: http_websocket.WSMessageNoDecodeText, /) -> typing.NoReturn:
        if message.type == aiohttp.WSMsgType.TEXT:
            msg = "Unexpected message type received TEXT, expected BINARY"
            raise errors.GatewayTransportError(msg)

        if message.type == aiohttp.WSMsgType.CLOSE:
            close_code = int(message.data)

            can_reconnect = close_code < 4000 or close_code in _RECONNECTABLE_CLOSE_CODES
            # str(message.extra) is used to cast the possible None to a string
            raise errors.GatewayServerClosedConnectionError(str(message.extra), close_code, can_reconnect)

        if message.type in {aiohttp.WSMsgType.CLOSING or message.type, aiohttp.WSMsgType.CLOSED}:
            # May be caused by the server shutting us down.
            # May be caused by Windows injecting an EOF if something disconnects, as some
            # network drivers appear to do this.
            msg = "Socket has closed"
            raise errors.GatewayConnectionError(msg)

        # Assume exception for now.
        reason = f"{message.data!r} [extra={message.extra!r}, type={message.type}]"
        raise errors.GatewayTransportError(reason) from self._ws.exception()

    async def _receive_and_check(self) -> bytes:  # noqa: RET503 - ruff doesn't understand `typing.NoReturn`
        message = await self._ws.receive()

        if message.type == aiohttp.WSMsgType.BINARY:
            assert isinstance(message.data, bytes)
            return self._inflator.decompress(message.data)

        self._handle_other_message(message)

    @classmethod
    async def connect(
        cls,
        *,
        http_settings: config.HTTPSettings,
        logger: logging.Logger,
        proxy_settings: config.ProxySettings,
        log_filterer: typing.Callable[[bytes], bytes],
        dumps: data_binding.JSONEncoder,
        loads: data_binding.JSONDecoder,
        url: str,
        headers: typing.Mapping[str, str] | None = None,
    ) -> _GatewayTransport:
        """Generate a single-use websocket connection.

        This uses a single connection in a TCP connector pool, with a one-use
        aiohttp client session.
        """
        exit_stack = contextlib.AsyncExitStack()

        try:
            try:
                connector = net.create_tcp_connector(http_settings=http_settings, dns_cache=False)
                client_session = await exit_stack.enter_async_context(
                    net.create_client_session(
                        connector=connector,
                        connector_owner=True,
                        http_settings=http_settings,
                        raise_for_status=True,
                        trust_env=proxy_settings.trust_env,
                    )
                )

                web_socket: aiohttp.ClientWebSocketResponse[typing.Literal[False]]
                web_socket = await exit_stack.enter_async_context(
                    client_session.ws_connect(
                        max_msg_size=0,
                        proxy=proxy_settings.url,
                        proxy_headers=proxy_settings.headers,
                        url=url,
                        headers=headers,
                        decode_text=False,
                        # We manage this ourselves
                        autoclose=False,
                    )
                )

                logger.debug("Using 'zstd-stream' compression")

                return cls(
                    ws=web_socket,
                    exit_stack=exit_stack,
                    logger=logger,
                    log_filterer=log_filterer,
                    loads=loads,
                    dumps=dumps,
                )

            except (TimeoutError, aiohttp.ClientConnectionError, aiohttp.ClientResponseError) as ex:
                # If we cannot do DNS lookup, this will fail with an aiohttp.ClientConnectionError
                # usually, but it might also fail with TimeoutError if its gets stuck in a weird way
                #
                # aiohttp.ClientResponseError has a really bad str, so we use the repr instead
                if isinstance(ex, aiohttp.ClientResponseError):
                    reason = repr(ex)
                elif isinstance(ex, TimeoutError):
                    reason = "Timeout exceeded"
                else:
                    reason = str(ex)
                raise errors.GatewayConnectionError(reason) from None

        except BaseException:
            await exit_stack.aclose()
            raise


def _upgrade_headers(properties: client_properties_impl.ClientProperties) -> dict[str, str]:
    # A browser's WebSocket upgrade carries these, but none of the fetch() headers it sends to the REST API.
    headers = {"User-Agent": properties.user_agent, "Origin": "https://discord.com"}
    if accept_language := properties.http_headers.get("Accept-Language"):
        headers["Accept-Language"] = accept_language
    return headers


def _serialize_datetime(dt: datetime.datetime | None) -> int | None:
    if dt is None:
        return None

    return int(dt.timestamp() * 1_000)


def _serialize_status(status: presences.Status) -> str:
    # Sending "offline" to the gateway won't do anything, we will have to
    # send "invisible" instead for this to work.
    return "invisible" if status is presences.Status.OFFLINE else status


def _serialize_activity(activity: presences.Activity | None) -> data_binding.JSONish:
    if activity is None:
        return None

    # Syntactic sugar, treat `name` as state if using `CUSTOM` and `state` is not passed.
    state: str | None
    if activity.type is presences.ActivityType.CUSTOM and activity.name and not activity.state:
        name = _CUSTOM_STATUS_NAME
        state = activity.name
    else:
        name = activity.name
        state = activity.state

    return {"name": name, "state": state, "type": int(activity.type), "url": activity.url}


class GatewayShardImpl(shard.GatewayShard):
    """Implementation of a V10 compatible gateway.

    !!! note
        If all four of `initial_activity`, `initial_idle_since`,
        `initial_is_afk`, and `initial_status` are not defined and left to their
        default values, then the presence will not be _updated_ on startup
        at all.
        If any of these _are_ specified, then any that are not specified will
        be set to sane defaults, which may change the previous status. This will
        only occur during startup, and is an artifact of how Discord manages
        these updates internally. All other calls to update the status of
        the shard will support partial updates.

    Parameters
    ----------
    token
        The bot, user, or bearer token to use.
    url
        The gateway URL to use. This should not contain a query-string or
        fragments.
    event_manager
        The event manager this shard should make calls to.
    event_factory
        The event factory this shard should use.
    dumps
        The JSON encoder this application should use.
    loads
        The JSON decoder this application should use.
    initial_activity
        The initial activity to appear to have for this shard, or
        [`None`][] if no activity should be set initially. This is the
        default.
    initial_idle_since
        The datetime to appear to be idle since, or [`None`][] if the
        shard should not provide this. The default is [`None`][].
    initial_is_afk
        Whether to appear to be AFK or not on login.
    initial_status
        The initial status to set on login for the shard.
    intents
        Collection of intents to use.
    capabilities
        Collection of capabilities to declare.

        These opt the application into gateway behaviors such as
        [`cord_mcp.discord.capabilities.GatewayCapabilities.CHANNEL_OBFUSCATION`][].
    large_threshold
        The number of members to have in a guild for it to be considered large.
    shard_id
        The shard ID.
    shard_count
        The shard count.
    http_settings
        The HTTP-related settings to use while negotiating a websocket.
    proxy_settings
        The proxy settings to use while negotiating a websocket.
    """

    __slots__: typing.Sequence[str] = (
        "_account_status",
        "_activity",
        "_allowed_guild_ids",
        "_capabilities",
        "_closing",
        "_dumps",
        "_event_factory",
        "_event_manager",
        "_gateway_url",
        "_guild_subscriptions_wakeup",
        "_handshake_event",
        "_heartbeat_latency",
        "_http_settings",
        "_idle_since",
        "_intents",
        "_is_afk",
        "_keep_alive_task",
        "_large_threshold",
        "_last_heartbeat_ack_received",
        "_last_heartbeat_sent",
        "_loads",
        "_logger",
        "_non_priority_rate_limit",
        "_proxy_settings",
        "_resume_gateway_url",
        "_seq",
        "_session_id",
        "_shard_count",
        "_shard_id",
        "_status",
        "_subscribed_guild_ids",
        "_token",
        "_token_refresh_callback",
        "_token_type",
        "_total_rate_limit",
        "_user_id",
        "_wanted_guild_ids",
        "_ws",
    )

    def __init__(
        self,
        *,
        dumps: data_binding.JSONEncoder = data_binding.default_json_dumps,
        loads: data_binding.JSONDecoder = data_binding.default_json_loads,
        initial_activity: presences.Activity | None = None,
        initial_idle_since: datetime.datetime | None = None,
        initial_is_afk: bool = False,
        initial_status: presences.Status = presences.Status.ONLINE,
        intents: intents_.Intents,
        capabilities: capabilities_.GatewayCapabilities = capabilities_.GatewayCapabilities.NONE,
        large_threshold: int = 250,
        shard_id: int = 0,
        shard_count: int = 1,
        http_settings: config.HTTPSettings,
        proxy_settings: config.ProxySettings,
        event_manager: event_manager_.EventManager,
        event_factory: event_factory_.EventFactory,
        allowed_guild_ids: frozenset[int] | None = None,
        token: str,
        token_type: applications.TokenType | str = applications.TokenType.BOT,
        token_refresh_callback: typing.Callable[[str], None] | None = None,
        url: str,
    ) -> None:
        # Until Discord reports the account's own status, op 3 hides this session instead of forcing it online.
        self._account_status = presences.Status.OFFLINE
        self._activity = initial_activity
        self._allowed_guild_ids = allowed_guild_ids
        self._capabilities = capabilities
        self._closing: asyncio.Future[None] | None = None
        self._event_manager = event_manager
        self._event_factory = event_factory
        self._gateway_url = url
        self._guild_subscriptions_wakeup = asyncio.Event()
        self._handshake_event: asyncio.Event | None = None
        self._heartbeat_latency = float("nan")
        self._http_settings = http_settings
        self._idle_since = initial_idle_since
        self._intents = intents
        self._is_afk = initial_is_afk
        self._keep_alive_task: asyncio.Task[None] | None = None
        self._large_threshold = large_threshold
        self._last_heartbeat_ack_received = float("nan")
        self._last_heartbeat_sent = float("nan")
        self._logger = logging.getLogger(f"cord_mcp.discord.gateway.{shard_id}")
        self._non_priority_rate_limit = rate_limits.WindowedBurstRateLimiter(
            f"shard {shard_id} non-priority rate limit", *_NON_PRIORITY_RATELIMIT
        )
        self._proxy_settings = proxy_settings
        self._resume_gateway_url: str | None = None
        self._seq: int | None = None
        self._session_id: str | None = None
        self._shard_count = shard_count
        self._shard_id = shard_id
        self._status = initial_status
        self._subscribed_guild_ids: set[str] = set()
        self._token = token
        self._token_refresh_callback = token_refresh_callback
        self._token_type = applications.TokenType(token_type.title())
        self._total_rate_limit = rate_limits.WindowedBurstRateLimiter(
            f"shard {shard_id} total rate limit", *_TOTAL_RATELIMIT
        )
        self._dumps = dumps
        self._loads = loads
        self._user_id: snowflakes.Snowflake | None = None
        self._wanted_guild_ids: dict[str, None] = {}
        self._ws: _GatewayTransport | None = None

    @property
    @typing.override
    def capabilities(self) -> capabilities_.GatewayCapabilities:
        return self._capabilities

    @property
    @typing.override
    def heartbeat_latency(self) -> float:
        return self._heartbeat_latency

    @property
    @typing.override
    def id(self) -> int:
        return self._shard_id

    @property
    @typing.override
    def intents(self) -> intents_.Intents:
        return self._intents

    @property
    @typing.override
    def is_alive(self) -> bool:
        return self._keep_alive_task is not None

    @property
    @typing.override
    def is_connected(self) -> bool:
        return self._ws is not None and self._handshake_event is not None and self._handshake_event.is_set()

    @property
    @typing.override
    def shard_count(self) -> int:
        return self._shard_count

    @typing.override
    async def close(self) -> None:
        keep_alive_task = self._keep_alive_task
        if not keep_alive_task:
            msg = "Cannot close an inactive shard"
            raise errors.ComponentStateConflictError(msg)

        if self._closing is not None:
            await self.join()
            return

        self._logger.info("shard has been requested to shutdown")
        await self._stop(keep_alive_task)
        self._logger.info("shard shutdown successfully")

    async def _stop(self, keep_alive_task: asyncio.Task[None], *, wait_for_listeners: bool = True) -> None:
        # Done once the caller stops waiting, which also stops the keep-alive from waiting for listeners.
        closing = self._closing = asyncio.get_running_loop().create_future()
        if not wait_for_listeners:
            _release(closing)

        try:
            await aio.cancel_and_wait((keep_alive_task,), on_cancel=functools.partial(_release, closing))
        finally:
            self._keep_alive_task = None
            self._handshake_event = None
            self._closing = None

        if not keep_alive_task.cancelled():
            keep_alive_task.result()

    @typing.override
    def get_user_id(self) -> snowflakes.Snowflake:
        self._check_if_connected()
        assert self._user_id is not None, "user_id was not known, this is probably a bug"
        return self._user_id

    @typing.override
    async def join(self) -> None:
        keep_alive_task = self._keep_alive_task
        if not keep_alive_task:
            msg = "Cannot join an inactive shard"
            raise errors.ComponentStateConflictError(msg)

        # A closing keep-alive waits for its ShardDisconnectedEvent listeners, so they cannot wait for it.
        if aio.waiting_owner() is self:
            return

        await asyncio.wait((keep_alive_task,))
        if not keep_alive_task.cancelled():
            keep_alive_task.result()

    def _raise_shut_down(self) -> typing.NoReturn:
        msg = f"shard {self._shard_id} has shut down"
        raise errors.ComponentStateConflictError(msg)

    async def _send_json(self, data: data_binding.JSONObject, *, internal: bool = False) -> None:
        await self._acquire_rate_limits(internal=internal)

        assert self._ws is not None
        await self._ws.send_json(data)

    async def _acquire_rate_limits(self, *, internal: bool) -> None:
        if internal:
            # Internal payloads belong to the current connection and are only sent while it is up
            await self._total_rate_limit.acquire()
            return

        session_id = self._session_id

        while True:
            try:
                await self._non_priority_rate_limit.acquire()
                await self._total_rate_limit.acquire()
            except _DisconnectedError:
                pass
            else:
                # The connection can also drop between the rate limit letting us through and us resuming
                if self.is_connected:
                    return

            await self._wait_for_reconnect(session_id)

    async def _wait_for_reconnect(self, session_id: str | None) -> None:
        # close() and a failed start() reset both attributes while we wait.
        keep_alive_task = self._keep_alive_task
        handshake_event = self._handshake_event
        if keep_alive_task is None or keep_alive_task.done() or handshake_event is None:
            self._raise_shut_down()

        handshake = asyncio.ensure_future(handshake_event.wait())
        try:
            await asyncio.wait((handshake, keep_alive_task), return_when=asyncio.FIRST_COMPLETED)
        finally:
            handshake.cancel()

        if keep_alive_task.done():
            self._raise_shut_down()

        if self._session_id != session_id:
            msg = f"shard {self._shard_id} started a new session"
            raise errors.SessionInvalidatedError(msg)

    def _check_if_connected(self) -> None:
        if not self.is_connected:
            msg = f"shard {self._shard_id} is not connected so it cannot be interacted with"
            raise errors.ComponentStateConflictError(msg)

    @typing.override
    async def request_guild_members(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        include_presences: serde.UnsetOr[bool] = msgspec.UNSET,
        query: str = "",
        limit: int = 0,
        users: serde.UnsetOr[snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        nonce: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        self._check_if_connected()
        if not query and not limit and not self._intents & intents_.Intents.GUILD_MEMBERS:
            raise errors.MissingIntentError(intents_.Intents.GUILD_MEMBERS)

        if include_presences and not self._intents & intents_.Intents.GUILD_PRESENCES:
            raise errors.MissingIntentError(intents_.Intents.GUILD_PRESENCES)

        if users is not msgspec.UNSET and (query or limit):
            msg = "Cannot specify limit/query with users"
            raise ValueError(msg)

        if not 0 <= limit <= 100:
            msg = "'limit' must be between 0 and 100, both inclusive"
            raise ValueError(msg)

        if users is not msgspec.UNSET and len(users) > 100:
            msg = "'users' is limited to 100 users"
            raise ValueError(msg)

        if nonce is not msgspec.UNSET and len(bytes(nonce, "utf-8")) > 32:
            msg = "'nonce' can be no longer than 32 byte characters long."
            raise ValueError(msg)

        payload = data_binding.JSONObjectBuilder()
        payload.put_snowflake("guild_id", guild)
        payload.put("presences", include_presences)
        payload.put("query", query)
        payload.put("limit", limit)
        payload.put_snowflake_array("user_ids", users)
        payload.put("nonce", nonce)

        await self._send_json({_OP: _REQUEST_GUILD_MEMBERS, _D: payload})

    @typing.override
    async def request_soundboard_sounds(self, guilds: snowflakes.SnowflakeishSequence[guilds.PartialGuild], /) -> None:
        self._check_if_connected()

        payload = data_binding.JSONObjectBuilder()
        payload.put_snowflake_array("guild_ids", guilds)

        await self._send_json({_OP: _REQUEST_SOUNDBOARD_SOUNDS, _D: payload})

    @typing.override
    async def request_channel_info(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], *, fields: typing.Sequence[shard.ChannelInfoField]
    ) -> None:
        self._check_if_connected()

        payload = data_binding.JSONObjectBuilder()
        payload.put_snowflake("guild_id", guild)
        payload.put("fields", [str(field) for field in fields])

        await self._send_json({_OP: _REQUEST_CHANNEL_INFO, _D: payload})

    @typing.override
    async def start(self) -> None:
        if self._keep_alive_task or self._handshake_event:
            msg = "Cannot run more than one instance of one shard concurrently"
            raise errors.ComponentStateConflictError(msg)

        handshake_event = self._handshake_event = asyncio.Event()
        keep_alive_task = asyncio.create_task(self._keep_alive(), name=f"keep alive (shard {self._shard_id})")
        self._keep_alive_task = keep_alive_task
        handshake = asyncio.ensure_future(handshake_event.wait())

        try:
            await asyncio.wait((handshake, keep_alive_task), return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            # A close() running meanwhile finishes the teardown itself.
            if self._closing is None:
                with contextlib.suppress(Exception):
                    await self._stop(keep_alive_task, wait_for_listeners=False)
            raise
        finally:
            handshake.cancel()

        if keep_alive_task.done():
            if self._closing is None:
                await self._stop(keep_alive_task)
            msg = f"shard {self._shard_id} was closed before it could start successfully"
            raise RuntimeError(msg)

    @typing.override
    async def update_presence(
        self,
        *,
        idle_since: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        afk: serde.UnsetOr[bool] = msgspec.UNSET,
        activity: serde.UnsetNoneOr[presences.Activity] = msgspec.UNSET,
        status: serde.UnsetOr[presences.Status] = msgspec.UNSET,
    ) -> None:
        self._check_if_connected()
        presence_payload = self._serialize_and_store_presence_payload(
            idle_since=idle_since, afk=afk, activity=activity, status=status
        )
        if self._token_type is applications.TokenType.USER:
            presence_payload = self._user_presence_payload(presence_payload, identify=False)

        try:
            await self._send_json({_OP: _PRESENCE_UPDATE, _D: presence_payload})
        except errors.SessionInvalidatedError:
            # The new IDENTIFY already carried the stored presence
            pass

    @typing.override
    async def update_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels.GuildVoiceChannel] | None,
        *,
        self_mute: serde.UnsetOr[bool] = msgspec.UNSET,
        self_deaf: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        self._check_if_connected()

        payload = data_binding.JSONObjectBuilder()
        payload.put_snowflake("guild_id", guild)
        payload.put_snowflake("channel_id", channel)
        payload.put("self_mute", self_mute)
        payload.put("self_deaf", self_deaf)

        await self._send_json({_OP: _VOICE_STATE_UPDATE, _D: payload})

    async def _send_heartbeat(self) -> None:
        self._logger.log(ux.TRACE, "sending HEARTBEAT [s:%s]", self._seq)
        await self._send_json({_OP: _HEARTBEAT, _D: self._seq}, internal=True)
        self._last_heartbeat_sent = time.time()

    async def _heartbeat(self, heartbeat_interval: float) -> None:
        # Prevent immediately zombie-ing.
        self._last_heartbeat_ack_received = time.time()
        self._logger.debug("starting heartbeat with interval %ss", heartbeat_interval)

        while True:
            if self._last_heartbeat_ack_received <= self._last_heartbeat_sent:
                # Gateway is zombie, close and request reconnect.
                self._logger.error(
                    "connection has not received a HEARTBEAT_ACK for approx %.1fs and is being disconnected; "
                    "will attempt to reconnect",
                    time.time() - self._last_heartbeat_ack_received,
                )
                return

            await self._send_heartbeat()

            await asyncio.sleep(heartbeat_interval)

    def _store_auth_token(self, data: data_binding.JSONObject) -> None:
        auth_token = data.get("auth_token")
        if not isinstance(auth_token, str) or not auth_token:
            return
        # RESUME and re-IDENTIFY must use the rotated token; the old one may already be revoked.
        self._token = auth_token
        self._logger.info("received a rotated auth token from READY")
        if self._token_refresh_callback is None:
            return
        try:
            self._token_refresh_callback(auth_token)
        except Exception as ex:
            # The exception text may contain the token.
            self._logger.error("token refresh callback raised %s", type(ex).__name__)

    def _store_account_status(self, settings: object) -> None:
        status = typing.cast("data_binding.JSONObject", settings).get("status") if isinstance(settings, dict) else None
        if isinstance(status, str) and status in _USER_SETTINGS_STATUSES:
            self._account_status = _USER_SETTINGS_STATUSES[status]

    def _is_guild_allowed(self, guild_id: str) -> bool:
        return self._allowed_guild_ids is None or int(guild_id) in self._allowed_guild_ids

    def _handle_user_dispatch(self, name: str, data: data_binding.JSONObject) -> None:
        if name == _READY:
            self._store_auth_token(data)
            self._store_account_status(data.get("user_settings"))
            guild_ids = (str(guild["id"]) for guild in data["guilds"])
            self._wanted_guild_ids = dict.fromkeys(filter(self._is_guild_allowed, guild_ids))

        elif name == _GUILD_CREATE:
            guild_id = str(data["id"])
            if self._is_guild_allowed(guild_id):
                self._wanted_guild_ids[guild_id] = None
                self._subscribed_guild_ids.discard(guild_id)
                self._guild_subscriptions_wakeup.set()

        elif name == _GUILD_DELETE:
            guild_id = str(data["id"])
            self._subscribed_guild_ids.discard(guild_id)
            # unavailable:true is an outage, not a leave; the guild comes back via GUILD_CREATE.
            if not data.get("unavailable"):
                self._wanted_guild_ids.pop(guild_id, None)

        elif name == _USER_SETTINGS_UPDATE:
            self._store_account_status(data)

    def _next_guild_subscriptions(self) -> dict[str, data_binding.JSONObject]:
        subscriptions: dict[str, data_binding.JSONObject] = {}
        for guild_id in self._wanted_guild_ids:
            if guild_id in self._subscribed_guild_ids:
                continue

            subscriptions[guild_id] = {
                "typing": True,
                "threads": True,
                "activities": True,
                "member_updates": True,
                "thread_member_lists": [],
                "members": [],
                "channels": {},
            }
            if (
                len(subscriptions) > 1
                and len(self._dumps({"subscriptions": subscriptions})) > _GUILD_SUBSCRIPTIONS_MAX_SIZE
            ):
                del subscriptions[guild_id]
                break

        return subscriptions

    async def _send_guild_subscriptions(self) -> None:
        failures = 0
        while subscriptions := self._next_guild_subscriptions():
            # Marked before sending so a GUILD_CREATE or GUILD_DELETE during the send can mark them unsent again
            self._subscribed_guild_ids.update(subscriptions)
            try:
                await self._send_json({_OP: _GUILD_SUBSCRIPTIONS_BULK, _D: {"subscriptions": subscriptions}})
            except Exception as ex:
                self._subscribed_guild_ids.difference_update(subscriptions)
                failures += 1
                if failures > _GUILD_SUBSCRIPTIONS_MAX_RETRIES:
                    self._logger.warning("gave up sending guild subscriptions for this connection: %r", ex)
                    return

                self._logger.debug("failed to send guild subscriptions, will retry: %r", ex)
                await asyncio.sleep(_GUILD_SUBSCRIPTIONS_RETRY_DELAY * failures)
                continue

            failures = 0
            await asyncio.sleep(_GUILD_SUBSCRIPTIONS_INTERVAL)

    async def _subscribe_guilds(self) -> None:
        # User sessions receive almost no guild events until they subscribe; bots get this from intents.
        # It is undocumented whether a resumed session keeps them, so every connection sends them again.
        self._subscribed_guild_ids.clear()
        while True:
            self._guild_subscriptions_wakeup.clear()
            await self._send_guild_subscriptions()
            await self._guild_subscriptions_wakeup.wait()

    async def _poll_events(self) -> None:
        assert self._ws is not None
        assert self._handshake_event is not None

        while True:
            payload = await self._ws.receive_json()

            op = payload[_OP]

            if op == _DISPATCH:
                name = payload[_T]
                data = payload[_D]
                self._seq = payload[_S]

                self._logger.log(ux.TRACE, "dispatching %s with seq %s", name, self._seq)

                if self._token_type is applications.TokenType.USER:
                    try:
                        self._handle_user_dispatch(name, data)
                    except Exception:
                        self._logger.exception("failed to track user session state from %s", name)

                if name == _READY:
                    # Raw payloads reach listeners and exception logs; the rotated token was already taken above.
                    data.pop("auth_token", None)
                    self._session_id = data["session_id"]
                    self._resume_gateway_url = data["resume_gateway_url"]
                    user_pl = data["user"]
                    self._user_id = snowflakes.Snowflake(user_pl["id"])

                    # TODO: Remove when rollout finishes
                    user = user_pl["username"] + (
                        "#" + user_pl["discriminator"] if user_pl["discriminator"] != "0" else ""
                    )
                    self._logger.info(
                        "shard is ready: %s guilds, %s (%s), session %r on v%s gateway",
                        len(data["guilds"]),
                        user,
                        self._user_id,
                        self._session_id,
                        data["v"],
                    )
                    self._handshake_event.set()

                elif name == _RESUMED:
                    self._logger.info("resumed session [session:%s, seq:%s]", self._session_id, self._seq)
                    self._handshake_event.set()
                elif name == _RATE_LIMITED:
                    self._logger.warning(
                        "rate-limited on opcode %d for %.1fs [session:%s, metadata:%s]",
                        data["opcode"],
                        data["retry_after"],
                        self._session_id,
                        data["meta"],
                    )

                try:
                    self._event_manager.consume_raw_event(name, self, data)
                except LookupError:
                    self._logger.debug("ignoring unknown event %s:\n    %r", name, data)

            elif op == _HEARTBEAT_ACK:
                now = time.time()
                self._last_heartbeat_ack_received = now
                self._heartbeat_latency = now - self._last_heartbeat_sent
                self._logger.log(ux.TRACE, "received HEARTBEAT ACK in %.1fms", self._heartbeat_latency * 1_000)

            elif op == _HEARTBEAT:
                self._logger.log(ux.TRACE, "sending heartbeat as requested by gateway")
                await self._send_heartbeat()

            elif op == _RECONNECT:
                self._logger.info("received instruction to reconnect, will resume existing session")
                return

            elif op == _INVALID_SESSION:
                can_reconnect = payload[_D]  # We can resume if the payload data is [`true`][].
                if not can_reconnect:
                    self._logger.info("received invalid session, will need to start a new session")
                    self._seq = None
                    self._resume_gateway_url = None
                    self._session_id = None
                else:
                    self._logger.info("received invalid session, will resume existing session")

                return

            else:
                self._logger.log(ux.TRACE, "unknown opcode %s received, it will be ignored...", op)

    def _build_identify_payload(
        self, properties: client_properties_impl.ClientProperties | None
    ) -> data_binding.JSONObject:
        if self._token_type is not applications.TokenType.USER:
            return {
                "token": self._token,
                "large_threshold": self._large_threshold,
                "properties": {
                    "os": f"{platform.system()} {platform.architecture()[0]}",
                    "browser": "cord-mcp",
                    "device": "cord-mcp",
                },
                "shard": [self._shard_id, self._shard_count],
                "intents": self._intents,
                "capabilities": self._capabilities,
                "presence": self._serialize_and_store_presence_payload(),
            }

        assert properties is not None
        return {
            "token": self._token,
            "capabilities": self._capabilities,
            "presence": self._user_presence_payload(self._serialize_and_store_presence_payload(), identify=True),
            "properties": properties.gateway_properties,
            "client_state": {"guild_versions": {}, "api_code_version": 0},
        }

    async def _connect(self) -> tuple[asyncio.Task[None], ...]:
        if self._ws is not None:
            msg = "Attempting to connect an already connected shard"
            raise errors.ComponentStateConflictError(msg)

        assert self._handshake_event is not None

        url_parts = urllib.parse.urlparse(self._resume_gateway_url or self._gateway_url, allow_fragments=True)

        query = dict(urllib.parse.parse_qsl(url_parts.query))
        query["v"] = str(urls.VERSION)
        query["encoding"] = "json"
        query["compress"] = "zstd-stream"

        url = urllib.parse.urlunparse(
            (url_parts.scheme, url_parts.netloc, url_parts.path, url_parts.params, urllib.parse.urlencode(query), "")
        )

        properties = (
            await client_properties_impl.get_client_properties()
            if self._token_type is applications.TokenType.USER
            else None
        )
        self._ws = await _GatewayTransport.connect(
            http_settings=self._http_settings,
            log_filterer=_log_filterer(self._token.encode()),
            logger=self._logger,
            proxy_settings=self._proxy_settings,
            loads=self._loads,
            dumps=self._dumps,
            url=url,
            headers=None if properties is None else _upgrade_headers(properties),
        )

        hello_payload = await self._ws.receive_json()
        initial_op = hello_payload[_OP]

        if initial_op == _RECONNECT:
            # It is possible that we receive RECONNECT as the initial opcode when the node we
            # are connecting to is being restarted but the load balancer doesn't know it yet
            self._logger.info(
                "received %s (RECONNECT) as first opcode. It is likely the node is being restarted, "
                "backing off and trying again",
                initial_op,
            )
            await self._ws.send_close(code=errors.ShardCloseCode.NORMAL_CLOSURE, message=b"Reconnecting")
            return ()

        if initial_op != _HELLO:
            # We expect the first opcode to be HELLO to begin the protocol
            self._logger.debug(
                "expected %s (HELLO) opcode, received %s which makes no sense, closing with PROTOCOL ERROR",
                _HELLO,
                initial_op,
            )
            await self._ws.send_close(code=errors.ShardCloseCode.PROTOCOL_ERROR, message=b"Expected HELLO op")
            msg = f"Expected opcode {_HELLO} (HELLO), but received {initial_op}"
            raise errors.GatewayError(msg)

        identify_payload = self._build_identify_payload(properties) if self._seq is None else None

        # Spawn lifetime tasks
        heartbeat_interval = float(hello_payload[_D]["heartbeat_interval"]) / 1_000.0
        heartbeat_task = asyncio.create_task(
            self._heartbeat(heartbeat_interval), name=f"heartbeat (shard {self._shard_id})"
        )
        poll_events_task = asyncio.create_task(self._poll_events(), name=f"poll events (shard {self._shard_id})")
        lifetime_tasks = (heartbeat_task, poll_events_task)

        try:
            # Rate-limits are per connection. A payload let through right before the drain on disconnect can queue up again
            self._total_rate_limit.close(_DisconnectedError())
            self._non_priority_rate_limit.close(_DisconnectedError())
            now = time.time()
            self._total_rate_limit.move_window(now)
            self._non_priority_rate_limit.move_window(now)

            # Perform handshake
            if self._seq is None:
                self._logger.info("identifying with new session")
                assert identify_payload is not None
                await self._send_json({_OP: _IDENTIFY, _D: identify_payload}, internal=True)
            else:
                self._logger.info("resuming session %s", self._session_id)
                await self._send_json(
                    {_OP: _RESUME, _D: {"token": self._token, "seq": self._seq, "session_id": self._session_id}},
                    internal=True,
                )

            # A shield would log the exception of every lifetime task that fails after the handshake.
            handshake = asyncio.ensure_future(self._handshake_event.wait())
            try:
                await asyncio.wait((handshake, *lifetime_tasks), return_when=asyncio.FIRST_COMPLETED)
            finally:
                handshake.cancel()

            if not handshake.done():
                for task in lifetime_tasks:
                    if task.done():
                        task.result()
                        break

        except BaseException:
            for task in lifetime_tasks:
                # Superseded by the error raised here; asyncio would log it as never retrieved.
                if task.done() and not task.cancelled():
                    task.exception()
            await aio.cancel_and_wait(lifetime_tasks)
            raise

        return lifetime_tasks

    # We rather keep everything we can here inline.
    async def _keep_alive(self) -> None:
        assert self._handshake_event is not None
        current_task = asyncio.current_task()
        assert current_task is not None

        lifetime_tasks: tuple[asyncio.Task[None], ...] = ()
        guild_subscriptions_task: asyncio.Task[None] | None = None
        connected = False
        cancelled = False
        last_started_at = -float("inf")
        backoff = rate_limits.ExponentialBackOff(base=_BACKOFF_BASE, maximum=_BACKOFF_CAP)

        while True:
            # A library that turns our cancellation into a connection error must not make us reconnect.
            if current_task.cancelling():
                return

            if time.time() - last_started_at < _BACKOFF_WINDOW:
                backoff_time = next(backoff)
                self._logger.info("backing off reconnecting for %.2fs", backoff_time)
                await asyncio.sleep(backoff_time)

            try:
                last_started_at = time.time()
                lifetime_tasks = await self._connect()

                if not self._handshake_event.is_set():
                    continue

                if self._token_type is applications.TokenType.USER and self._closing is None:
                    guild_subscriptions_task = asyncio.create_task(
                        self._subscribe_guilds(), name=f"guild subscriptions (shard {self._shard_id})"
                    )

                connected = True
                await self._dispatch_and_wait(self._event_factory.deserialize_connected_event(self))
                await aio.first_completed(*lifetime_tasks)

                # Since nothing went wrong, we can reset the backoff and try again
                backoff.reset()

            except ConnectionResetError:
                self._logger.warning("connection got reset by server. Will retry shortly")

            except errors.GatewayConnectionError as ex:
                self._logger.warning("failed to communicate with server, reason was: %r. Will retry shortly", ex.reason)

            except errors.GatewayTransportError:
                self._logger.exception("encountered transport error. Will try to reconnect shorty")

            except errors.GatewayServerClosedConnectionError as ex:
                if not ex.can_reconnect:
                    self._logger.info(
                        "server has closed the connection permanently [code:%s, reason:%s]", ex.code, ex.reason
                    )
                    raise

                self._logger.info(
                    "server has closed the connection, will attempt to reconnect [code:%s, reason:%s]",
                    ex.code,
                    ex.reason,
                )

                # We don't want to back off from this. If Discord keep closing the connection, it is their issue.
                # If we back off here, we'll find a mass outage will prevent shards from becoming healthy on
                # reconnect in large sharded bots for a very long period of time.
                backoff.reset()

            except errors.GatewayError:
                self._logger.exception("encountered gateway error")
                raise

            except asyncio.CancelledError:
                cancelled = True
                return

            except Exception:
                self._logger.exception("encountered some unhandled error")
                raise

            finally:
                # Mark as disconnected first so nothing is sent on the dead connection while cleaning up
                ws = self._ws
                self._ws = None
                # A close or cancellation can stop us after the handshake but before ShardConnectedEvent.
                was_connected, connected = connected, False
                self._handshake_event.clear()

                # Cancel any left-over tasks
                tasks = (*lifetime_tasks, guild_subscriptions_task) if guild_subscriptions_task else lifetime_tasks
                guild_subscriptions_task = None
                # Each step runs even if an earlier one is cancelled, so the connection is never left open
                try:
                    await aio.cancel_and_wait(tasks)
                finally:
                    # Wake queued payloads so they wait for the next connection (see `_acquire_rate_limits`)
                    self._total_rate_limit.close(_DisconnectedError())
                    self._non_priority_rate_limit.close(_DisconnectedError())

                    if ws:
                        permanently = cancelled or self._closing is not None
                        await self._close_ws(ws, was_connected=was_connected, permanently=permanently)

    async def _close_ws(self, ws: _GatewayTransport, *, was_connected: bool, permanently: bool) -> None:
        try:
            if permanently:
                await ws.send_close(code=errors.ShardCloseCode.GOING_AWAY, message=b"shard disconnecting permanently")
            else:
                await ws.send_close(code=_RESUME_CLOSE_CODE, message=b"shard disconnecting temporarily")
        finally:
            if was_connected:
                # We dispatched the connected event, so we can dispatch the disconnected one too
                await self._dispatch_and_wait(self._event_factory.deserialize_disconnected_event(self))

    async def _dispatch_and_wait(self, event: base_events.Event) -> None:
        closing = self._closing
        # A closing keep-alive is not cancelled again, so its listeners must not wait for it in join().
        await aio.wait_for_listeners(
            functools.partial(self._event_manager.dispatch, event, return_tasks=True),
            owner=None if closing is None else self,
            stop=closing,
        )

    def _serialize_and_store_presence_payload(
        self,
        idle_since: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        afk: serde.UnsetOr[bool] = msgspec.UNSET,
        status: serde.UnsetOr[presences.Status] = msgspec.UNSET,
        activity: serde.UnsetNoneOr[presences.Activity] = msgspec.UNSET,
    ) -> data_binding.JSONObject:
        if activity is msgspec.UNSET:
            activity = self._activity
        else:
            self._activity = activity

        if status is msgspec.UNSET:
            status = self._status
        else:
            self._status = status

        if idle_since is msgspec.UNSET:
            idle_since = self._idle_since
        else:
            self._idle_since = idle_since

        if afk is msgspec.UNSET:
            afk = self._is_afk
        else:
            self._is_afk = afk

        payload = data_binding.JSONObjectBuilder()
        payload.put("since", idle_since, conversion=_serialize_datetime)
        payload.put("afk", afk)
        payload.put("game", activity, conversion=_serialize_activity)
        payload.put("status", _serialize_status(status))
        return payload

    def _user_presence_payload(self, presence: data_binding.JSONObject, *, identify: bool) -> data_binding.JSONObject:
        payload = dict(presence)
        game = payload.pop("game", None)
        payload["activities"] = [game] if game else []
        # "unknown" only means "keep the account's status" in IDENTIFY; op 3 needs a real status.
        if not identify and self._status is presences.Status.UNKNOWN:
            payload["status"] = _serialize_status(self._account_status)
        return payload
